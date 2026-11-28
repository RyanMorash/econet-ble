"""Stand-ins for Home Assistant so setup and poll gates can be imported.

The protocol tests load rheem_ble.py by file path because that module has no
Home Assistant imports. The coordinator, config flow, and entity update live
in modules that do. These stubs implement only the names those modules touch.
"""

from __future__ import annotations

import importlib.machinery
import sys
import types


class _Any:
    """Attribute access returns the attribute name."""

    def __getattr__(self, name: str) -> str:
        return name


class _Subscriptable:
    def __class_getitem__(cls, item: object) -> type:
        return cls


class _Description:
    def __init__(self, **kwargs: object) -> None:
        self.__dict__.update(kwargs)


class _EntityKey:
    def __init__(self, key: str, device_id: object) -> None:
        self.key = key
        self.device_id = device_id

    def __hash__(self) -> int:
        return hash((self.key, self.device_id))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _EntityKey) and (
            self.key,
            self.device_id,
        ) == (other.key, other.device_id)


class PassiveBluetoothDataUpdate:
    def __class_getitem__(cls, item: object) -> type:
        return cls

    def __init__(
        self,
        devices: dict | None = None,
        entity_descriptions: dict | None = None,
        entity_names: dict | None = None,
        entity_data: dict | None = None,
    ) -> None:
        self.devices = {} if devices is None else devices
        self.entity_descriptions = (
            {} if entity_descriptions is None else entity_descriptions
        )
        self.entity_names = {} if entity_names is None else entity_names
        self.entity_data = {} if entity_data is None else entity_data


class DeviceInfo:
    def __init__(self, **kwargs: object) -> None:
        object.__setattr__(self, "_data", dict(kwargs))

    def __setattr__(self, key: str, value: object) -> None:
        self._data[key] = value

    def __getattr__(self, key: str) -> object:
        try:
            return self._data[key]
        except KeyError as err:
            raise AttributeError(key) from err

    def update(self, other: object) -> None:
        if isinstance(other, DeviceInfo):
            self._data.update(other._data)
        else:
            self._data.update(other)


class CoreState:
    running = object()
    not_running = object()


class BluetoothScanningMode:
    ACTIVE = "active"


class BluetoothReachabilityIntent:
    CONNECTION = "connection"


class ConfigEntry:
    def __class_getitem__(cls, item: object) -> type:
        return cls


class ActiveBluetoothProcessorCoordinator:
    def __class_getitem__(cls, item: object) -> type:
        return cls

    def __init__(
        self,
        hass: object,
        logger: object,
        *,
        address: str,
        mode: object,
        update_method: object,
        needs_poll_method: object,
        poll_method: object,
        connectable: bool,
        scan_interval: float,
        scan_duration: float,
    ) -> None:
        self.hass = hass
        self.address = address
        self.mode = mode
        self.update_method = update_method
        self.needs_poll_method = needs_poll_method
        self.poll_method = poll_method
        self.connectable = connectable
        self.scan_interval = scan_interval
        self.scan_duration = scan_duration

    def async_start(self) -> object:
        self.started = True
        return lambda: setattr(self, "stopped", True)


class ConfigFlow:
    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__()

    def __init__(self) -> None:
        self.hass = None
        self.context: dict = {}
        self._current_ids: set[str] = set()

    def async_abort(self, *, reason: str) -> dict:
        return {"type": "abort", "reason": reason}

    async def async_set_unique_id(self, unique_id: str) -> None:
        self.unique_id = unique_id

    def _abort_if_unique_id_configured(self) -> None:
        return None

    def async_show_form(
        self,
        *,
        step_id: str,
        description_placeholders: dict | None = None,
        data_schema: object = None,
        errors: dict | None = None,
    ) -> dict:
        return {
            "type": "form",
            "step_id": step_id,
            "description_placeholders": description_placeholders,
            "data_schema": data_schema,
            "errors": errors,
        }

    def async_create_entry(self, *, title: str, data: dict) -> dict:
        created = {"type": "create_entry", "title": title, "data": data}
        self.created = created
        return created

    def _async_current_ids(self, include_ignore: bool = False) -> set[str]:
        # The flow's own __init__ does not call ConfigFlow.__init__.
        return set(getattr(self, "_current_ids", ()))


class AbortFlow(Exception):
    pass


class Schema:
    def __init__(self, fields: dict) -> None:
        self.fields = fields


class _Field:
    def __init__(self, key: str) -> None:
        self.key = key


class In:
    def __init__(self, mapping: dict) -> None:
        self.mapping = mapping


class BluetoothAPI:
    def __init__(self) -> None:
        self.devices: dict[str, object | None] = {}
        self.cleared: list[str] = []
        self.diagnostics = "no connectable adapter"
        self.discovered: list = []
        self.scanner_count = 1
        self.scans = 0
        self.rediscovered: list[str] = []
        self.registry = DeviceRegistry()
        self.discover = None

    def reset(self) -> None:
        self.devices.clear()
        self.cleared.clear()
        self.diagnostics = "no connectable adapter"
        self.discovered = []
        self.scanner_count = 1
        self.scans = 0
        self.rediscovered.clear()
        self.registry = DeviceRegistry()
        self.discover = None

    def async_ble_device_from_address(
        self, hass: object, address: str, connectable: bool = True
    ) -> object | None:
        return self.devices.get(address)

    def async_clear_advertisement_history(self, hass: object, address: str) -> None:
        self.cleared.append(address)

    def async_address_reachability_diagnostics(
        self, hass: object, address: str, intent: object
    ) -> str:
        return self.diagnostics

    def async_discovered_service_info(
        self, hass: object, connectable: bool = True
    ) -> list:
        if self.discover is not None:
            return self.discover()
        return list(self.discovered)

    def async_scanner_count(self, hass: object, connectable: bool = True) -> int:
        return self.scanner_count

    async def async_request_active_scan(self, hass: object) -> None:
        self.scans += 1

    def async_rediscover_address(self, hass: object, address: str) -> None:
        self.rediscovered.append(address)


class DeviceRegistry:
    def __init__(self) -> None:
        self.created: list[tuple] = []
        self.fail = False

    def async_get_or_create_from_info(
        self, *, config_entry_id: str, device_info: DeviceInfo
    ) -> None:
        if self.fail:
            raise RuntimeError("registry down")
        self.created.append((config_entry_id, device_info))


def _module(name: str) -> types.ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    module = types.ModuleType(name)
    module.__path__ = []
    module.__package__ = name.rpartition(".")[0]
    sys.modules[name] = module
    if "." in name:
        parent = _module(name.rpartition(".")[0])
        setattr(parent, name.rpartition(".")[2], module)
    return module


class _HALoader:
    def create_module(self, spec: importlib.machinery.ModuleSpec) -> types.ModuleType:
        return _module(spec.name)

    def exec_module(self, module: types.ModuleType) -> None:
        return None


class _HAFinder:
    def find_spec(self, fullname: str, path: object, target: object = None):
        if fullname != "homeassistant" and not fullname.startswith("homeassistant."):
            return None
        if fullname in sys.modules:
            return None
        return importlib.machinery.ModuleSpec(fullname, _HALoader())


def install() -> BluetoothAPI:
    """Register the stubs. Safe to call more than once."""
    if getattr(install, "api", None) is not None:
        return install.api

    sys.meta_path.insert(0, _HAFinder())
    api = BluetoothAPI()
    ha = _module("homeassistant")
    components = _module("homeassistant.components")
    bluetooth = _module("homeassistant.components.bluetooth")
    bluetooth.BluetoothReachabilityIntent = BluetoothReachabilityIntent
    bluetooth.BluetoothScanningMode = BluetoothScanningMode
    bluetooth.BluetoothServiceInfoBleak = object
    bluetooth.async_address_reachability_diagnostics = (
        api.async_address_reachability_diagnostics
    )
    bluetooth.async_ble_device_from_address = api.async_ble_device_from_address
    bluetooth.async_clear_advertisement_history = api.async_clear_advertisement_history
    bluetooth.async_discovered_service_info = api.async_discovered_service_info
    bluetooth.async_request_active_scan = api.async_request_active_scan
    bluetooth.async_scanner_count = api.async_scanner_count
    bluetooth.async_rediscover_address = api.async_rediscover_address

    processor = _module("homeassistant.components.bluetooth.active_update_processor")
    processor.ActiveBluetoothProcessorCoordinator = ActiveBluetoothProcessorCoordinator
    passive = _module("homeassistant.components.bluetooth.passive_update_processor")
    passive.PassiveBluetoothDataProcessor = _Subscriptable
    passive.PassiveBluetoothDataUpdate = PassiveBluetoothDataUpdate
    passive.PassiveBluetoothEntityKey = _EntityKey
    passive.PassiveBluetoothProcessorEntity = _Subscriptable

    sensor = _module("homeassistant.components.sensor")
    sensor.SensorDeviceClass = _Any()
    sensor.SensorStateClass = _Any()
    sensor.SensorEntity = _Subscriptable
    sensor.SensorEntityDescription = _Description

    binary = _module("homeassistant.components.binary_sensor")
    binary.BinarySensorDeviceClass = _Any()
    binary.BinarySensorEntity = _Subscriptable
    binary.BinarySensorEntityDescription = _Description

    const = _module("homeassistant.const")
    const.EntityCategory = _Any()
    const.Platform = _Any()
    const.UnitOfElectricCurrent = _Any()
    const.UnitOfElectricPotential = _Any()
    const.UnitOfPressure = _Any()
    const.UnitOfTemperature = _Any()
    const.UnitOfTime = _Any()
    const.PERCENTAGE = "%"
    const.REVOLUTIONS_PER_MINUTE = "rpm"

    config_entries = _module("homeassistant.config_entries")
    config_entries.ConfigFlow = ConfigFlow
    config_entries.ConfigFlowResult = dict
    config_entries.ConfigEntry = ConfigEntry

    core = _module("homeassistant.core")
    core.CoreState = CoreState
    core.HomeAssistant = _Subscriptable
    core.callback = lambda fn: fn

    helpers = _module("homeassistant.helpers")
    device_registry = _module("homeassistant.helpers.device_registry")
    device_registry.CONNECTION_BLUETOOTH = "bluetooth"
    device_registry.DeviceInfo = DeviceInfo
    device_registry.async_get = lambda hass: api.registry
    helpers.device_registry = device_registry

    redact = _module("homeassistant.helpers.redact")
    redact.REDACTED = "**REDACTED**"
    redact.partial_redact = lambda address: f"{address[:4]}***"

    def async_redact_data(data: dict, to_redact: set) -> dict:
        return {
            key: "**REDACTED**" if key in to_redact else value
            for key, value in data.items()
        }

    redact.async_redact_data = async_redact_data
    entity = _module("homeassistant.helpers.entity")
    entity.EntityDescription = _Subscriptable

    bdt = _module("bluetooth_data_tools")

    def human_readable_name(
        device: object, name: str, address: str
    ) -> str:
        return name or address

    bdt.human_readable_name = human_readable_name

    probatio = _module("probatio")
    probatio.Schema = Schema
    probatio.Optional = _Field
    probatio.Required = _Field
    probatio.In = In

    install.api = api
    return api


install.api = None
