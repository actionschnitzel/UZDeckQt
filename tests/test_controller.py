import ctypes
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from controller import ControllerError, ControllerNavigation, ControllerReader


class ControllerNavigationTests(unittest.TestCase):
    def test_button_edges_and_direction_repeat(self):
        navigation = ControllerNavigation()
        self.assertEqual(navigation.update({"a", "down"}, True, 0), ["down", "a"])
        self.assertEqual(navigation.update({"a", "down"}, True, 0.3), [])
        self.assertEqual(navigation.update({"a", "down"}, True, 0.4), ["down"])
        self.assertEqual(navigation.update({"a", "down"}, True, 0.52), ["down"])
        self.assertEqual(navigation.update(set(), True, 0.6), [])
        self.assertEqual(navigation.update({"a", "up"}, True, 0.7), ["up", "a"])

    def test_inactive_window_never_dispatches_held_buttons(self):
        navigation = ControllerNavigation()
        self.assertEqual(navigation.update({"a", "down"}, False, 0), [])
        self.assertEqual(navigation.update({"a", "down"}, True, 1), [])
        self.assertEqual(navigation.update({"a", "down"}, True, 2), [])
        navigation.update(set(), True, 3)
        self.assertEqual(navigation.update({"a", "down"}, True, 4), ["down", "a"])

    def test_opposing_directions_are_neutral(self):
        navigation = ControllerNavigation()
        self.assertEqual(navigation.update({"up", "down"}, True, 0), [])

    def test_shoulder_buttons_dispatch_once_per_press(self):
        navigation = ControllerNavigation()
        self.assertEqual(navigation.update({"lb"}, True, 0), ["lb"])
        self.assertEqual(navigation.update({"lb"}, True, 1), [])
        self.assertEqual(navigation.update({"rb"}, True, 2), ["rb"])

    def test_l3_dispatches_once_per_press(self):
        navigation = ControllerNavigation()
        self.assertEqual(navigation.update({"l3"}, True, 0), ["l3"])
        self.assertEqual(navigation.update({"l3"}, True, 1), [])

    def test_horizontal_buttons_dispatch_once_per_press(self):
        navigation = ControllerNavigation()
        self.assertEqual(navigation.update({"left"}, True, 0), ["left"])
        self.assertEqual(navigation.update({"left"}, True, 1), [])
        self.assertEqual(navigation.update({"right"}, True, 2), ["right"])

    def test_held_button_is_ignored_after_modal_navigation(self):
        navigation = ControllerNavigation()
        self.assertEqual(navigation.update({"a"}, False, 0), [])
        self.assertEqual(navigation.update(set(), True, 1), [])
        self.assertEqual(navigation.update({"a"}, True, 2), ["a"])


class VirtualControllerTests(unittest.TestCase):
    def test_virtual_gamepad_input_and_disconnect(self):
        try:
            reader = ControllerReader()
        except ControllerError as exc:
            self.skipTest(str(exc))
        self.addCleanup(reader.close)
        sdl = reader.sdl
        try:
            attach = sdl.SDL_JoystickAttachVirtual
            detach = sdl.SDL_JoystickDetachVirtual
            set_button = sdl.SDL_JoystickSetVirtualButton
            set_axis = sdl.SDL_JoystickSetVirtualAxis
        except AttributeError:
            self.skipTest("SDL2 unterstützt keine virtuellen Joysticks")
        attach.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        attach.restype = ctypes.c_int
        detach.argtypes = [ctypes.c_int]
        detach.restype = ctypes.c_int
        sdl.SDL_JoystickOpen.argtypes = [ctypes.c_int]
        sdl.SDL_JoystickOpen.restype = ctypes.c_void_p
        sdl.SDL_JoystickClose.argtypes = [ctypes.c_void_p]
        sdl.SDL_JoystickClose.restype = None
        set_button.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint8]
        set_button.restype = ctypes.c_int
        set_axis.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int16]
        set_axis.restype = ctypes.c_int
        baseline = reader.read()[1]
        index = attach(1, 6, 15, 1)
        self.assertGreaterEqual(index, 0)
        try:
            joystick = sdl.SDL_JoystickOpen(index)
            self.assertTrue(joystick)
            try:
                self.assertEqual(reader.read()[1], baseline + 1)
                self.assertEqual(set_button(joystick, 0, 1), 0)
                self.assertEqual(set_axis(joystick, 1, 20000), 0)
                pressed, _ = reader.read()
                self.assertTrue({"a", "down"}.issubset(pressed))
            finally:
                sdl.SDL_JoystickClose(joystick)
        finally:
            self.assertEqual(detach(index), 0)
        self.assertEqual(reader.read()[1], baseline)


if __name__ == "__main__":
    unittest.main()
