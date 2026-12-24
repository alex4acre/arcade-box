"""Pairs and unpairs Bluetooth controllers, so nobody needs the desktop's menus.

bluetoothctl does the searching and agrees to the pairing. Everything else goes
through busctl, because its answers are easy to read reliably.
"""
import re
import shutil
import subprocess
import time

SEARCH_SECONDS = 60
NAMES = ("joy-con", "joycon", "controller", "gamepad", "joystick", "8bitdo")


class BluetoothError(Exception):
    """A problem worded so it can go straight on the screen."""


def _busctl(*args, timeout=10):
    try:
        done = subprocess.run(["busctl", "--system", *args], capture_output=True, text=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, "it took too long"
    except OSError as e:
        return False, str(e)
    return done.returncode == 0, (done.stdout if done.returncode == 0 else done.stderr).strip()


def _unquote(word):
    """busctl writes strings the way C does, with \" and \303\251."""
    if not word.startswith('"'):
        return word
    return word[1:-1].encode("latin-1", "replace").decode("unicode_escape").encode("latin-1", "replace").decode(
        "utf-8", "replace") if word.isascii() else word[1:-1]


def _end(kind, i):
    """Where the single type starting at kind[i] ends."""
    if kind[i] == "a":
        return _end(kind, i + 1)
    if kind[i] in "({":
        i += 1
        while kind[i] not in ")}":
            i = _end(kind, i)
    return i + 1


def _value(kind, words):
    """Read one value of this D-Bus type from busctl's words."""
    if kind == "v":
        return _value(next(words), words)
    if kind.startswith("a{"):
        split = _end(kind, 2)
        return {_value(kind[2:split], words): _value(kind[split:-1], words) for _ in range(int(next(words)))}
    if kind[0] == "a":
        return [_value(kind[1:], words) for _ in range(int(next(words)))]
    if kind[0] == "(":
        values, i = [], 1
        while kind[i] != ")":
            end = _end(kind, i)
            values.append(_value(kind[i:end], words))
            i = end
        return tuple(values)
    word = next(words)
    if kind == "b":
        return word == "true"
    if kind == "d":
        return float(word)
    return int(word) if kind in "ynqiuxt" else _unquote(word)


def _parse(text):
    words = iter(re.findall(r'"(?:[^"\\]|\\.)*"|[^\s"]+', text))
    return _value(next(words), words)


def _objects():
    """Everything Bluetooth knows about: {path: {interface: {property: value}}}."""
    # Not busctl's JSON: it can't write the maker's data that many devices
    # send, and then it prints nothing at all.
    ok, text = _busctl("call", "org.bluez", "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")
    if not ok:
        if "denied" in text.lower():
            raise BluetoothError("Arcade Box isn't allowed to use Bluetooth on this Pi.")
        if any(t in text.lower() for t in ("not provided", "unknown", "not found", "no such")):
            raise BluetoothError("Bluetooth isn't running on this Pi.")
        raise BluetoothError(f"Bluetooth didn't answer: {text[:60] or 'no reason given'}")
    try:
        return _parse(text)
    except (StopIteration, RuntimeError, ValueError, IndexError):
        raise BluetoothError("Arcade Box couldn't understand this Pi's Bluetooth.")


def _check_installed():
    if not shutil.which("bluetoothctl") or not shutil.which("busctl"):
        raise BluetoothError("Bluetooth isn't installed. In a terminal: sudo apt install bluez")


def _adapter():
    for path, found in sorted(_objects().items()):
        if "org.bluez.Adapter1" in found:
            return path, found["org.bluez.Adapter1"]
    raise BluetoothError("This Pi has no Bluetooth, or it's switched off.")


def _device(path):
    return _objects().get(path, {}).get("org.bluez.Device1", {})


def is_controller(device):
    kind = device.get("Class", 0)
    return (device.get("Icon") == "input-gaming"
            or kind >> 8 & 31 == 5 and kind >> 2 & 15 in (1, 2)     # a joystick or gamepad
            or device.get("Appearance") in (0x3C3, 0x3C4)
            or any(n in device.get("Name", "").lower() for n in NAMES))


def _name(device):
    return device.get("Alias") or device.get("Name") or "Controller"


class _Search:
    """Looks for devices for as long as it's open."""

    def __init__(self):
        self.process = subprocess.Popen(["bluetoothctl", "--agent", "NoInputNoOutput"], stdin=subprocess.PIPE,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
        self.asked = 0

    def send(self, *commands):
        try:
            self.process.stdin.write("".join(c + "\n" for c in commands))
            self.process.stdin.flush()
        except OSError:
            raise BluetoothError("The Bluetooth search stopped. Try again.")

    def start(self):
        """Ask again now and then: at first it may not be ready to listen."""
        if time.monotonic() - self.asked > 2:
            self.asked = time.monotonic()
            self.send("default-agent", "scan on")

    def close(self):
        try:
            self.process.stdin.close()
        except OSError:
            pass
        self.process.terminate()
        try:
            self.process.wait(3)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()


def _connect(path, stop, tries=4):
    for i in range(tries):
        if _device(path).get("Connected") or stop.is_set():
            break
        _busctl("call", "org.bluez", path, "org.bluez.Device1", "Connect", timeout=20)
        stop.wait(1)
    return bool(_device(path).get("Connected"))


def add_controller(progress, stop, seconds=SEARCH_SECONDS):
    """Find a controller in pairing mode and connect it. Returns its name, or
    "" if stop (an Event) was set first."""
    _check_installed()
    progress("Turning on Bluetooth...")
    if shutil.which("rfkill"):
        subprocess.run(["rfkill", "unblock", "bluetooth"], capture_output=True, timeout=10)
    adapter, state = _adapter()
    if not state.get("Powered"):
        _busctl("set-property", "org.bluez", adapter, "org.bluez.Adapter1", "Powered", "b", "true")
        stop.wait(1)
        if not _adapter()[1].get("Powered"):
            raise BluetoothError("Bluetooth won't turn on. Restart the Pi and try again.")

    search, failed = _Search(), {}
    end = time.monotonic() + seconds
    try:
        while not stop.is_set():
            left = end - time.monotonic()
            if left <= 0:
                raise BluetoothError(next(iter(failed.values()), "No new controller found. Were its lights running?"))
            progress(f"Searching... {int(left) + 1}")
            found = _objects()
            if not found.get(adapter, {}).get("org.bluez.Adapter1", {}).get("Discovering"):
                search.start()
            for path, interfaces in found.items():
                device = interfaces.get("org.bluez.Device1", {})
                # RSSI, the signal strength, is only there while it can be heard.
                if "RSSI" not in device or device.get("Connected") or not is_controller(device):
                    continue
                name = _name(device)
                progress(f"Found {name}. Connecting...")
                search.send("scan off")     # connecting works better without it
                search.asked = 0
                stop.wait(0.5)
                if device.get("Paired"):
                    if _connect(path, stop, tries=1):
                        return name
                    # It has been paired with something else since, so start over.
                    _busctl("call", "org.bluez", adapter, "org.bluez.Adapter1", "RemoveDevice", "o", path)
                    break
                ok, error = _busctl("call", "org.bluez", path, "org.bluez.Device1", "Pair", timeout=30)
                if not ok and "already" not in error.lower() and not _device(path).get("Paired"):
                    failed[path] = f"{name} didn't pair. Hold its button until the lights run, and try again."
                    break
                # Trusted controllers reconnect by themselves when a button is pressed.
                _busctl("set-property", "org.bluez", path, "org.bluez.Device1", "Trusted", "b", "true")
                if _connect(path, stop):
                    return name
                failed[path] = f"{name} paired but didn't connect. Press a button on it."
                break
            stop.wait(0.7)
        return ""
    finally:
        search.close()


def paired_controllers():
    """[(path, name, connected)] for the controllers this Pi remembers."""
    found = [(path, interfaces["org.bluez.Device1"]) for path, interfaces in sorted(_objects().items())
             if "org.bluez.Device1" in interfaces]
    found = [(path, d) for path, d in found if d.get("Paired") and is_controller(d)]
    names = [_name(d) for _, d in found]
    # Tell two of the same kind apart by the end of their address.
    return [(path, _name(d) + (f" {d.get('Address', path)[-5:]}" if names.count(_name(d)) > 1 else ""),
             bool(d.get("Connected"))) for path, d in found]


def status():
    """(why Bluetooth can't be used or "", how many controllers are paired)"""
    try:
        _check_installed()
        _adapter()
        return "", len(paired_controllers())
    except BluetoothError as e:
        return str(e), 0


def remove_controller(path):
    """Disconnect a controller and forget it."""
    ok, error = _busctl("call", "org.bluez", path.rsplit("/", 1)[0], "org.bluez.Adapter1", "RemoveDevice", "o", path)
    if not ok and path in _objects():
        raise BluetoothError(f"Couldn't remove it: {error}")
