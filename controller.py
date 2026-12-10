import ctypes
import ctypes.util
from pathlib import Path
import sys


class ControllerError(Exception):
    pass


class ControllerReader:
    BUTTONS = {"a": 0, "b": 1, "x": 2, "y": 3, "up": 11, "down": 12}

    def __init__(self):
        if getattr(sys, "frozen", False):
            library = str(Path(__file__).resolve().parent / "libSDL2-2.0.so.0")
        else:
            library = ctypes.util.find_library("SDL2-2.0") or ctypes.util.find_library("SDL2")
        if not library:
            raise ControllerError("SDL2 ist nicht installiert.")
        try:
            self.sdl = ctypes.CDLL(library)
            self._configure()
        except (OSError, AttributeError) as exc:
            raise ControllerError(f"SDL2 konnte nicht geladen werden: {exc}") from exc
        self.controllers = {}
        self.sdl.SDL_SetHint(b"SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", b"1")
        if self.sdl.SDL_InitSubSystem(0x2000) != 0:
            raise ControllerError(f"Controller konnten nicht initialisiert werden: {self._error()}")
        self.sdl.SDL_GameControllerEventState(0)
        self.sdl.SDL_JoystickEventState(0)

    def _configure(self):
        functions = {
            "SDL_SetHint": ([ctypes.c_char_p, ctypes.c_char_p], ctypes.c_int),
            "SDL_InitSubSystem": ([ctypes.c_uint32], ctypes.c_int),
            "SDL_QuitSubSystem": ([ctypes.c_uint32], None),
            "SDL_GetError": ([], ctypes.c_char_p),
            "SDL_NumJoysticks": ([], ctypes.c_int),
            "SDL_JoystickUpdate": ([], None),
            "SDL_JoystickEventState": ([ctypes.c_int], ctypes.c_int),
            "SDL_JoystickGetDeviceInstanceID": ([ctypes.c_int], ctypes.c_int32),
            "SDL_IsGameController": ([ctypes.c_int], ctypes.c_int),
            "SDL_GameControllerEventState": ([ctypes.c_int], ctypes.c_int),
            "SDL_GameControllerOpen": ([ctypes.c_int], ctypes.c_void_p),
            "SDL_GameControllerClose": ([ctypes.c_void_p], None),
            "SDL_GameControllerGetAttached": ([ctypes.c_void_p], ctypes.c_int),
            "SDL_GameControllerGetButton": ([ctypes.c_void_p, ctypes.c_int], ctypes.c_uint8),
            "SDL_GameControllerGetAxis": ([ctypes.c_void_p, ctypes.c_int], ctypes.c_int16),
        }
        for name, (arguments, result) in functions.items():
            function = getattr(self.sdl, name)
            function.argtypes = arguments
            function.restype = result

    def _error(self):
        message = self.sdl.SDL_GetError()
        return message.decode("utf-8", errors="replace") if message else "Unbekannter SDL2-Fehler"

    def read(self):
        self.sdl.SDL_JoystickUpdate()
        for instance, handle in list(self.controllers.items()):
            if not self.sdl.SDL_GameControllerGetAttached(handle):
                self.sdl.SDL_GameControllerClose(handle)
                del self.controllers[instance]
        count = self.sdl.SDL_NumJoysticks()
        if count < 0:
            raise ControllerError(f"Controller konnten nicht abgefragt werden: {self._error()}")
        for index in range(count):
            if not self.sdl.SDL_IsGameController(index):
                continue
            instance = self.sdl.SDL_JoystickGetDeviceInstanceID(index)
            if instance < 0:
                raise ControllerError(f"Controller konnte nicht identifiziert werden: {self._error()}")
            if instance not in self.controllers:
                handle = self.sdl.SDL_GameControllerOpen(index)
                if not handle:
                    raise ControllerError(f"Controller konnte nicht geöffnet werden: {self._error()}")
                self.controllers[instance] = handle
        pressed = set()
        for handle in self.controllers.values():
            pressed.update(
                name for name, button in self.BUTTONS.items()
                if self.sdl.SDL_GameControllerGetButton(handle, button)
            )
            axis = self.sdl.SDL_GameControllerGetAxis(handle, 1)
            if axis < -16000:
                pressed.add("up")
            elif axis > 16000:
                pressed.add("down")
        return pressed, len(self.controllers)

    def close(self):
        for handle in self.controllers.values():
            self.sdl.SDL_GameControllerClose(handle)
        self.controllers.clear()
        self.sdl.SDL_QuitSubSystem(0x2000)


class ControllerNavigation:
    def __init__(self):
        self.previous = set()
        self.direction = None
        self.next_repeat = None

    def update(self, pressed, active, now):
        actions = []
        direction = None
        if ("up" in pressed) != ("down" in pressed):
            direction = "up" if "up" in pressed else "down"
        if not active:
            self.next_repeat = None
        elif direction != self.direction:
            if direction:
                actions.append(direction)
                self.next_repeat = now + 0.4
            else:
                self.next_repeat = None
        elif direction and self.next_repeat is not None and now >= self.next_repeat:
            actions.append(direction)
            self.next_repeat = now + 0.12
        if active:
            actions.extend(button for button in ("a", "b", "x", "y")
                           if button in pressed and button not in self.previous)
        self.previous = set(pressed)
        self.direction = direction
        return actions
