"""Detect active Windows audio sessions outside this process."""

import ctypes
import os
import uuid
from ctypes import wintypes
from typing import Callable, Iterable, Optional


class AudioSessionDetectionError(RuntimeError):
    pass


class _Guid(ctypes.Structure):
    _fields_ = [
        ("data1", ctypes.c_uint32),
        ("data2", ctypes.c_uint16),
        ("data3", ctypes.c_uint16),
        ("data4", ctypes.c_ubyte * 8),
    ]


def _guid(value: str) -> _Guid:
    parsed = uuid.UUID(value)
    return _Guid(
        parsed.time_low,
        parsed.time_mid,
        parsed.time_hi_version,
        (ctypes.c_ubyte * 8)(*parsed.bytes[8:]),
    )


_CLASS_MMDEVICE_ENUMERATOR = _guid(
    "BCDE0395-E52F-467C-8E3D-C4579291692E"
)
_IID_MMDEVICE_ENUMERATOR = _guid(
    "A95664D2-9614-4F35-A746-DE8DB63617E6"
)
_IID_AUDIO_SESSION_MANAGER2 = _guid(
    "77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"
)
_IID_AUDIO_SESSION_CONTROL2 = _guid(
    "BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"
)
_RPC_E_CHANGED_MODE = ctypes.c_long(0x80010106).value
_AUDCLNT_E_DEVICE_INVALIDATED = ctypes.c_long(0x88890004).value

# These are COM vtable positions after accounting for inherited interfaces.
_ENUM_AUDIO_ENDPOINTS = 3
_DEVICE_COLLECTION_GET_COUNT = 3
_DEVICE_COLLECTION_ITEM = 4
_DEVICE_ACTIVATE = 3
_SESSION_MANAGER_GET_ENUMERATOR = 5
_SESSION_ENUMERATOR_GET_COUNT = 3
_SESSION_ENUMERATOR_GET_SESSION = 4
_SESSION_CONTROL_GET_STATE = 3
_SESSION_CONTROL2_GET_PROCESS_ID = 14
_IUnknown_QUERY_INTERFACE = 0
_IUnknown_RELEASE = 2
_AUDIO_SESSION_ACTIVE = 1


def _check_hresult(result: int, operation: str) -> None:
    if result < 0:
        raise AudioSessionDetectionError(
            f"{operation} failed with HRESULT 0x{result & 0xFFFFFFFF:08X}"
        )


def _call(
    interface,
    method_index: int,
    result_type,
    argument_types: tuple,
    *arguments,
):
    vtable = ctypes.cast(
        interface,
        ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)),
    ).contents
    function = ctypes.WINFUNCTYPE(
        result_type,
        ctypes.c_void_p,
        *argument_types,
    )(vtable[method_index])
    return function(interface, *arguments)


def _release(interface) -> None:
    if interface.value:
        _call(interface, _IUnknown_RELEASE, wintypes.ULONG, ())
        interface.value = None


def _active_process_ids() -> Iterable[int]:
    try:
        ole32 = ctypes.WinDLL("ole32")
    except OSError as error:
        raise AudioSessionDetectionError(
            f"Could not load Windows audio APIs: {error}"
        ) from error

    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoUninitialize.argtypes = []
    ole32.CoUninitialize.restype = None
    ole32.CoCreateInstance.argtypes = [
        ctypes.POINTER(_Guid),
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_Guid),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    ole32.CoCreateInstance.restype = ctypes.c_long

    initialize_result = ole32.CoInitializeEx(None, 0)
    if initialize_result < 0 and initialize_result != _RPC_E_CHANGED_MODE:
        _check_hresult(initialize_result, "CoInitializeEx")
    should_uninitialize = initialize_result >= 0

    devices = ctypes.c_void_p()
    enumerator = ctypes.c_void_p()
    try:
        result = ole32.CoCreateInstance(
            ctypes.byref(_CLASS_MMDEVICE_ENUMERATOR),
            None,
            23,
            ctypes.byref(_IID_MMDEVICE_ENUMERATOR),
            ctypes.byref(enumerator),
        )
        _check_hresult(result, "CoCreateInstance(MMDeviceEnumerator)")

        result = _call(
            enumerator,
            _ENUM_AUDIO_ENDPOINTS,
            ctypes.c_long,
            (ctypes.c_int, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)),
            0,
            1,
            ctypes.byref(devices),
        )
        _check_hresult(result, "EnumAudioEndpoints")
        return _active_process_ids_for_devices(devices)
    finally:
        _release(devices)
        _release(enumerator)
        if should_uninitialize:
            ole32.CoUninitialize()


def _active_process_ids_for_devices(devices) -> list[int]:
    device_count = ctypes.c_uint()
    result = _call(
        devices,
        _DEVICE_COLLECTION_GET_COUNT,
        ctypes.c_long,
        (ctypes.POINTER(ctypes.c_uint),),
        ctypes.byref(device_count),
    )
    _check_hresult(result, "IMMDeviceCollection.GetCount")

    process_ids = []
    for device_index in range(device_count.value):
        device = ctypes.c_void_p()
        result = _call(
            devices,
            _DEVICE_COLLECTION_ITEM,
            ctypes.c_long,
            (ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)),
            device_index,
            ctypes.byref(device),
        )
        _check_hresult(result, "IMMDeviceCollection.Item")
        try:
            process_ids.extend(_active_process_ids_for_device(device))
        finally:
            _release(device)
    return process_ids


def _active_process_ids_for_device(device) -> list[int]:
    manager = ctypes.c_void_p()
    sessions = ctypes.c_void_p()
    try:
        result = _call(
            device,
            _DEVICE_ACTIVATE,
            ctypes.c_long,
            (
                ctypes.POINTER(_Guid),
                wintypes.DWORD,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_void_p),
            ),
            ctypes.byref(_IID_AUDIO_SESSION_MANAGER2),
            23,
            None,
            ctypes.byref(manager),
        )
        _check_hresult(result, "IMMDevice.Activate(IAudioSessionManager2)")

        result = _call(
            manager,
            _SESSION_MANAGER_GET_ENUMERATOR,
            ctypes.c_long,
            (ctypes.POINTER(ctypes.c_void_p),),
            ctypes.byref(sessions),
        )
        _check_hresult(result, "IAudioSessionManager2.GetSessionEnumerator")
        return _active_process_ids_for_sessions(sessions)
    finally:
        _release(sessions)
        _release(manager)


def _active_process_ids_for_sessions(sessions) -> list[int]:
    session_count = ctypes.c_int()
    result = _call(
        sessions,
        _SESSION_ENUMERATOR_GET_COUNT,
        ctypes.c_long,
        (ctypes.POINTER(ctypes.c_int),),
        ctypes.byref(session_count),
    )
    _check_hresult(result, "IAudioSessionEnumerator.GetCount")

    process_ids = []
    for session_index in range(session_count.value):
        session = ctypes.c_void_p()
        result = _call(
            sessions,
            _SESSION_ENUMERATOR_GET_SESSION,
            ctypes.c_long,
            (ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)),
            session_index,
            ctypes.byref(session),
        )
        _check_hresult(result, "IAudioSessionEnumerator.GetSession")
        control = ctypes.c_void_p()
        try:
            result = _call(
                session,
                _IUnknown_QUERY_INTERFACE,
                ctypes.c_long,
                (ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p)),
                ctypes.byref(_IID_AUDIO_SESSION_CONTROL2),
                ctypes.byref(control),
            )
            _check_hresult(result, "QueryInterface(IAudioSessionControl2)")

            state = ctypes.c_int()
            result = _call(
                control,
                _SESSION_CONTROL_GET_STATE,
                ctypes.c_long,
                (ctypes.POINTER(ctypes.c_int),),
                ctypes.byref(state),
            )
            _check_hresult(result, "IAudioSessionControl.GetState")
            if state.value != _AUDIO_SESSION_ACTIVE:
                continue

            process_id = wintypes.DWORD()
            result = _call(
                control,
                _SESSION_CONTROL2_GET_PROCESS_ID,
                ctypes.c_long,
                (ctypes.POINTER(wintypes.DWORD),),
                ctypes.byref(process_id),
            )
            if result == _AUDCLNT_E_DEVICE_INVALIDATED:
                continue
            _check_hresult(result, "IAudioSessionControl2.GetProcessId")
            if process_id.value:
                process_ids.append(process_id.value)
        finally:
            _release(control)
            _release(session)
    return process_ids


class WindowsAudioSessionDetector:
    def __init__(
        self,
        process_id: Optional[int] = None,
        active_process_ids_provider: Optional[Callable[[], Iterable[int]]] = None,
    ):
        self._process_id = os.getpid() if process_id is None else process_id
        self._active_process_ids_provider = active_process_ids_provider

    def has_external_audio(self) -> bool:
        if self._active_process_ids_provider is not None:
            process_ids = self._active_process_ids_provider()
        elif os.name == "nt":
            process_ids = _active_process_ids()
        else:
            return False

        return any(
            process_id not in (0, self._process_id)
            for process_id in process_ids
        )
