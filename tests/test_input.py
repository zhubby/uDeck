"""
[INPUT]: 依赖隔离 evdev 设备与 Qt 事件循环。
[OUTPUT]: 验证按钮边沿、sysfs 预筛选、输入交接与断线重连。
[POS]: 输入层回归；不连接真实输入设备。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""

import errno
import os
import sys
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

from udeck import input as input_module
from udeck.input import ButtonState, Gamepad


@pytest.fixture
def stock_gamepad(monkeypatch, request):
    application = QCoreApplication.instance() or QCoreApplication([])
    reader, writer = os.pipe()
    events = []
    device = SimpleNamespace(
        name="ClockworkPI uConsole", path="/dev/input/event7", fd=reader, uniq="20230713",
        info=SimpleNamespace(vendor=0x1EAF, product=0x0024),
        capabilities=lambda: {1: list(range(288, 304)), 3: [0, 1, 16, 17]},
        active_keys=lambda: [], grab=lambda: None, ungrab=lambda: None,
        close=lambda: None, read=lambda: list(events),
    )
    monkeypatch.setitem(sys.modules, "evdev", SimpleNamespace(
        InputDevice=lambda path: device, list_devices=lambda: [device.path],
        ecodes=SimpleNamespace(EV_KEY=1, EV_SYN=0, SYN_DROPPED=3, EV_ABS=3, BTN_MISC=256),
    ))
    monkeypatch.setattr(input_module, "sys", SimpleNamespace(platform="linux"))
    gamepad = Gamepad(getattr(request, "param", None))
    gamepad._test_application = application
    yield gamepad, device, events
    gamepad.close()
    os.close(reader)
    os.close(writer)


def test_stock_abxy_works_on_first_launch_without_a_saved_profile(stock_gamepad):
    gamepad, device, events = stock_gamepad
    actions = []
    gamepad.action.connect(actions.append)
    gamepad.set_foreground(True)
    for code in (289, 290, 288, 291):
        events[:] = [SimpleNamespace(type=1, code=code, value=1),
                     SimpleNamespace(type=1, code=code, value=0)]
        gamepad._read()
    assert actions == ["accept", "back", "context", "quick-settings"]


def test_unknown_firmware_does_not_receive_a_guessed_button_mapping(stock_gamepad):
    gamepad, device, events = stock_gamepad
    device.uniq = "unknown-firmware"
    actions = []
    gamepad.action.connect(actions.append)
    gamepad.set_foreground(True)
    events[:] = [SimpleNamespace(type=1, code=289, value=1)]
    gamepad._read()
    assert actions == []


@pytest.mark.parametrize("stock_gamepad", [{
    "fingerprint": "1eaf:0024:another-device", "buttons": {"289": "accept"},
}], indirect=True)
def test_profile_from_a_different_device_is_not_applied(stock_gamepad):
    gamepad, device, events = stock_gamepad
    actions = []
    gamepad.action.connect(actions.append)
    gamepad.set_foreground(True)
    events[:] = [SimpleNamespace(type=1, code=289, value=1)]
    gamepad._read()
    assert actions == []


@pytest.mark.parametrize("stock_gamepad", [{
    "fingerprint": "1eaf:0024:20230713", "buttons": {"289": "back"},
}], indirect=True)
def test_saved_custom_mapping_overrides_stock_defaults(stock_gamepad):
    gamepad, device, events = stock_gamepad
    actions = []
    gamepad.action.connect(actions.append)
    gamepad.set_foreground(True)
    events[:] = [SimpleNamespace(type=1, code=289, value=1)]
    gamepad._read()
    assert actions == ["back"]


def test_foreground_status_and_button_ownership_are_released_together(stock_gamepad):
    gamepad, device, events = stock_gamepad
    status = {}
    gamepad.status.connect(status.update)
    gamepad.set_foreground(True)
    assert status["foreground"] is True
    assert status["grabbed"] is True
    gamepad.set_foreground(False)
    assert status["foreground"] is False
    assert status["grabbed"] is False
    assert gamepad.device is None


def test_notifier_setup_failure_closes_candidate_device(stock_gamepad, monkeypatch):
    gamepad, device, _ = stock_gamepad
    closed = []
    device.close = lambda: closed.append(True)

    class BrokenNotifier:
        class Type:
            Read = object()

        def __init__(self, *_args):
            raise RuntimeError("notifier failed")

    monkeypatch.setattr(input_module, "QSocketNotifier", BrokenNotifier)
    gamepad.set_foreground(True)

    assert closed == [True]
    assert gamepad.device is None and gamepad.notifier is None


def test_post_setup_failure_releases_transferred_device(stock_gamepad, monkeypatch):
    gamepad, device, _ = stock_gamepad
    closed = []
    device.close = lambda: closed.append(True)
    device.active_keys = lambda: (_ for _ in ()).throw(RuntimeError("device disappeared"))

    gamepad.set_foreground(True)

    assert closed == [True]
    assert gamepad.device is None and gamepad.notifier is None


def test_repeated_foreground_keeps_device_and_held_buttons_without_status_churn(stock_gamepad):
    gamepad, device, events = stock_gamepad
    statuses, edges = [], []
    gamepad.status.connect(statuses.append)
    gamepad.button.connect(lambda action, pressed: edges.append((action, pressed)))
    gamepad.set_foreground(True)
    events[:] = [SimpleNamespace(type=1, code=289, value=1)]
    gamepad._read()
    statuses.clear()

    gamepad.set_foreground(True)

    assert not statuses
    assert gamepad.device is device and gamepad.grabbed
    assert gamepad.reconnect.isActive()
    assert edges == [("accept", True)]
    gamepad.set_foreground(False)
    assert edges[-1] == ("accept", False)
    assert not gamepad.reconnect.isActive()
    statuses.clear()
    gamepad.set_foreground(False)
    assert not statuses


def test_foreground_disconnect_still_reconnects_without_a_focus_change(stock_gamepad):
    gamepad, device, _ = stock_gamepad
    gamepad.set_foreground(True)
    gamepad._close()
    assert gamepad.device is None and gamepad.reconnect.isActive()
    gamepad._connect()
    assert gamepad.device is device and gamepad.grabbed


def test_busy_focus_handoff_accepts_back_without_waiting_for_device_reconnect(stock_gamepad):
    gamepad, device, events = stock_gamepad
    attempts, actions = [], []

    def grab():
        attempts.append(True)
        if len(attempts) == 1:
            raise OSError(errno.EBUSY, 'Previous window still owns the gamepad')

    device.grab = grab
    gamepad.action.connect(actions.append)
    gamepad.set_foreground(True)
    loop = QEventLoop()
    QTimer.singleShot(200, loop.quit)
    loop.exec()
    events[:] = [SimpleNamespace(type=1, code=290, value=1),
                 SimpleNamespace(type=1, code=290, value=0)]
    gamepad._read()
    assert actions == ['back']


def test_held_launch_button_does_not_block_a_fresh_back_press(stock_gamepad):
    gamepad, device, events = stock_gamepad
    device.active_keys = lambda: [289]
    actions = []
    gamepad.action.connect(actions.append)
    gamepad.set_foreground(True)
    assert gamepad.grabbed
    events[:] = [SimpleNamespace(type=1, code=code, value=value) for code, value in (
        (289, 1), (290, 1), (290, 0), (289, 0), (289, 1), (289, 0))]
    gamepad._read()
    assert actions == ['back', 'accept']


def test_prepared_device_keeps_back_events_until_foreground_delivery_is_enabled(stock_gamepad):
    gamepad, _, events = stock_gamepad
    actions = []
    gamepad.action.connect(actions.append)
    gamepad.set_delivery_enabled(False)
    gamepad.set_foreground(True)
    assert gamepad.grabbed and not gamepad.notifier.isEnabled()
    events[:] = [SimpleNamespace(type=1, code=290, value=1), SimpleNamespace(type=1, code=290, value=0)]
    gamepad._read()
    assert actions == []
    gamepad.set_delivery_enabled(True)
    gamepad._read()
    assert actions == ['back']


def test_busy_focus_handoff_stops_retrying_when_the_window_loses_focus(stock_gamepad):
    gamepad, device, _ = stock_gamepad
    attempts = []

    def grab():
        attempts.append(True)
        raise OSError(errno.EBUSY, 'Previous window still owns the gamepad')

    device.grab = grab
    gamepad.set_foreground(True)
    gamepad.set_foreground(False)
    loop = QEventLoop()
    QTimer.singleShot(100, loop.quit)
    loop.exec()
    assert len(attempts) == 1
    assert not gamepad.grabbed and gamepad.device is None
    assert not gamepad.reconnect.isActive()


def test_device_removal_during_busy_handoff_returns_to_device_reconnect(stock_gamepad):
    gamepad, device, _ = stock_gamepad
    attempts = []

    def grab():
        attempts.append(True)
        raise OSError(errno.EBUSY if len(attempts) == 1 else errno.ENODEV, 'Device unavailable')

    device.grab = grab
    gamepad.set_foreground(True)
    loop = QEventLoop()
    QTimer.singleShot(100, loop.quit)
    loop.exec()
    assert len(attempts) == 2
    assert not gamepad.grabbed and gamepad.device is None
    assert gamepad.reconnect.isActive()


def test_gamepad_handoff_does_not_open_unrelated_input_interfaces(stock_gamepad, tmp_path, monkeypatch):
    gamepad, device, _ = stock_gamepad
    gamepad.sysfs_root = tmp_path
    unrelated = '/dev/input/event0'
    for path, name, vendor, product in (
        (unrelated, 'ClockworkPI uConsole Keyboard', '1eaf', '0024'),
        (device.path, 'ClockworkPI uConsole', '1eaf', '0024'),
    ):
        base = tmp_path / path.rsplit('/', 1)[1] / 'device'
        (base / 'id').mkdir(parents=True)
        (base / 'name').write_text(name)
        (base / 'id/vendor').write_text(vendor)
        (base / 'id/product').write_text(product)
    opened = []
    keyboard = SimpleNamespace(name='ClockworkPI uConsole Keyboard', info=device.info,
                               capabilities=device.capabilities, close=lambda: None)

    def open_device(path):
        opened.append(path)
        return device if path == device.path else keyboard

    monkeypatch.setattr(sys.modules['evdev'], 'list_devices', lambda: [unrelated, device.path])
    monkeypatch.setattr(sys.modules['evdev'], 'InputDevice', open_device)
    gamepad.set_foreground(True)
    assert gamepad.grabbed
    assert opened == [device.path]


@pytest.mark.parametrize('vendor', [None, 'invalid'])
def test_unreadable_sysfs_identity_falls_back_to_evdev_validation(stock_gamepad, tmp_path, vendor):
    gamepad, device, _ = stock_gamepad
    gamepad.sysfs_root = tmp_path
    if vendor is not None:
        base = tmp_path / 'event7/device/id'
        base.mkdir(parents=True)
        (base / 'vendor').write_text(vendor)
    gamepad.set_foreground(True)
    assert gamepad.device is device and gamepad.grabbed


def test_reused_input_path_is_rechecked_after_hotplug(stock_gamepad, tmp_path):
    gamepad, device, _ = stock_gamepad
    gamepad.sysfs_root = tmp_path
    base = tmp_path / 'event7/device'
    (base / 'id').mkdir(parents=True)
    (base / 'id/vendor').write_text('1eaf')
    (base / 'id/product').write_text('0024')
    (base / 'name').write_text('ClockworkPI uConsole Keyboard')
    gamepad.set_foreground(True)
    assert gamepad.device is None and not gamepad.grabbed
    (base / 'name').write_text('ClockworkPI uConsole')
    gamepad._connect()
    assert gamepad.device is device and gamepad.grabbed


@pytest.mark.parametrize("name", ["ClockworkPI uConsole Mouse", "ClockworkPI uConsole Keyboard"])
def test_keyboard_and_mouse_interfaces_are_never_grabbed(stock_gamepad, name):
    gamepad, device, events = stock_gamepad
    device.name = name
    gamepad.set_foreground(True)
    assert gamepad.device is None
    assert gamepad.grabbed is False


def test_keyboard_directions_complete_a_saved_mixed_input_profile(stock_gamepad):
    gamepad, device, events = stock_gamepad
    status = {}
    gamepad.status.connect(status.update)
    gamepad.set_foreground(True)
    assert status.get("mapped") is True
    assert status["verified"] is False
    profile = gamepad.set_profile(
        {"289": "accept", "290": "back", "288": "context", "291": "quick-settings"},
        keyboard_directions=["up", "down", "left", "right"],
    )
    assert status["verified"] is True
    assert profile["keyboardDirections"] == ["up", "down", "left", "right"]


def test_buttons_only_fire_once_and_release_on_focus_loss():
    router = ButtonState({289: "accept", 290: "back"})
    assert router.key(289, 1) == "accept"
    assert router.key(289, 2) is None
    assert router.key(289, 1) is None
    assert router.key(289, 0) is None
    assert router.key(289, 1) == "accept"
    router.reset()
    assert router.pressed == set()


def test_gamepad_reports_real_press_and_release_for_application_drag(stock_gamepad):
    gamepad, device, events = stock_gamepad
    edges = []
    gamepad.button.connect(lambda action, pressed: edges.append((action, pressed)))
    gamepad.set_foreground(True)
    for value in (1, 2, 1, 0):
        events[:] = [SimpleNamespace(type=1, code=289, value=value)]
        gamepad._read()
    assert edges == [('accept', True), ('accept', False)]


def test_direction_edges_include_diagonals_and_release_on_disconnect(stock_gamepad):
    gamepad, _, _ = stock_gamepad
    edges = []
    gamepad.direction.connect(lambda action, pressed: edges.append((action, pressed)))
    gamepad.axis_actions = {0: "left", 1: "up"}
    gamepad._update_direction()
    gamepad._update_direction()
    assert edges == [("left", True), ("up", True)]
    gamepad.axis_actions[0] = "right"
    gamepad._update_direction()
    assert edges[-2:] == [("left", False), ("right", True)]
    gamepad._close()
    assert edges[-2:] == [("right", False), ("up", False)]
    assert not gamepad.pressed_directions


def test_unknown_buttons_do_not_become_keyboard_shortcuts():
    router = ButtonState({289: "accept"})
    assert router.key(30, 1) is None
    assert router.key(288, 1) is None


def test_stock_start_select_report_diagnostic_edges_without_becoming_shell_actions(stock_gamepad):
    gamepad, _, events = stock_gamepad
    edges, actions = [], []
    gamepad.auxiliaryButton.connect(lambda key, pressed: edges.append((key, pressed)))
    gamepad.action.connect(actions.append)
    gamepad.set_foreground(True)
    for code in (296, 297):
        events[:] = [SimpleNamespace(type=1, code=code, value=value) for value in (1, 2, 1, 0)]
        gamepad._read()
    assert edges == [("select", True), ("select", False), ("start", True), ("start", False)]
    assert not actions
    events[:] = [SimpleNamespace(type=1, code=297, value=1)]
    gamepad._read()
    gamepad.set_foreground(False)
    assert edges[-1] == ("start", False)


def test_malformed_mapping_does_not_crash_or_map_keyboard_letters():
    router = ButtonState({"invalid": "accept", "30": "accept", "289": "unknown"})
    assert router.mapping == {}


def test_held_gamepad_disconnection_during_grab_is_not_fatal():
    from types import SimpleNamespace

    from PySide6.QtCore import QCoreApplication

    from udeck.input import Gamepad

    application = QCoreApplication.instance() or QCoreApplication([])

    def disconnected():
        raise OSError("device removed")

    gamepad = Gamepad()
    gamepad.foreground = True
    gamepad.device = SimpleNamespace(active_keys=disconnected, close=lambda: None)
    gamepad._try_grab()
    assert not gamepad.grabbed
    assert gamepad.device is None
    assert application is not None
