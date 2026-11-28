"""Gates that decide whether a Rheem unit is polled, stored, or set up.

Advertisements do not carry readings. Polling stops if a skipped advertisement
stays cached, a water heater is stored as a furnace, or a failed command
replaces a live sensor. These tests lock those decisions.
"""

import importlib.util
import os
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from bleak import BleakError

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STUB_PATH = os.path.join(os.path.dirname(__file__), "ha_stubs.py")
_spec = importlib.util.spec_from_file_location("ha_stubs", _STUB_PATH)
_ha = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_ha)
api = _ha.install()

from custom_components.rheem_ble import binary_sensor as binary_mod
from custom_components.rheem_ble import config_flow as flow_mod
from custom_components.rheem_ble import coordinator as coord_mod
from custom_components.rheem_ble import diagnostics as diag_mod
from custom_components.rheem_ble import sensor as sensor_mod
from custom_components.rheem_ble.__init__ import (
    async_remove_entry,
    async_setup_entry,
)
from custom_components.rheem_ble.const import CONF_DEVICE, CONF_MAC_ADDRESS
from custom_components.rheem_ble.rheem_ble import CommandResult, EquipmentType
from homeassistant.const import Platform

ADDRESS = "AA:BB:CC:DD:EE:FF"
CoreState = _ha.CoreState
RheemBLEConfigFlow = flow_mod.RheemBLEConfigFlow
RheemBLECoordinator = coord_mod.RheemBLECoordinator


def _info(connectable=True, device="adapter", address=ADDRESS, name="EcoNet-1"):
    return SimpleNamespace(
        address=address, connectable=connectable, device=device, name=name
    )


def _coordinator(state=CoreState.running):
    hass = SimpleNamespace(state=state)
    return RheemBLECoordinator(
        hass, ADDRESS, EquipmentType.GAS_FURNACE, "entry-1"
    )


def _by_command(update):
    return {key.key: value for key, value in update.entity_data.items()}


class _Entry:
    def __init__(self, unique_id, data):
        self.unique_id = unique_id
        self.data = data
        self.entry_id = "entry-1"
        self.runtime_data = None
        self.unloads = []
        self.platforms = None

    def async_on_unload(self, callback):
        self.unloads.append(callback)


class _Hass:
    def __init__(self):
        self.config_entries = self
        self.state = CoreState.running

    async def async_forward_entry_setups(self, entry, platforms):
        entry.platforms = list(platforms)


class _PollClient:
    instances = []
    results = []
    error = None

    def __init__(self, address, ble_device=None, **kwargs):
        self.address = address
        self.ble_device = ble_device
        _PollClient.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def read_system_status(self, equipment_type):
        self.equipment_type = equipment_type
        if _PollClient.error is not None:
            raise _PollClient.error
        return list(_PollClient.results)


class _DetectClient:
    instances = []
    result = EquipmentType.GAS_FURNACE

    def __init__(self, address, ble_device=None):
        self.address = address
        self.ble_device = ble_device
        _DetectClient.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def detect_equipment_type(self):
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result


@pytest.fixture(autouse=True)
def _reset_fakes():
    api.reset()
    _PollClient.instances = []
    _PollClient.results = []
    _PollClient.error = None
    _DetectClient.instances = []
    _DetectClient.result = EquipmentType.GAS_FURNACE
    yield


class TestPollGate:
    def test_advertisement_has_no_readings(self):
        coordinator = _coordinator()
        assert coordinator.connectable is True
        assert coordinator.mode == "active"
        assert coordinator.scan_interval == 60
        assert coordinator.scan_duration == 10
        assert coordinator._parse_advertisement(_info()) == {}

    def test_skipped_poll_drops_the_cached_advertisement(self):
        """EcoNet advertisements repeat. A poll that does not start has to
        forget the cached copy, or Home Assistant never delivers the next one.
        """
        device = object()
        api.devices[ADDRESS] = device
        stopped = _coordinator(CoreState.not_running)
        assert stopped._needs_poll(_info(), None) is False

        early = _coordinator()
        assert early._needs_poll(_info(), 59.9) is False

        unseen = _coordinator()
        api.devices.clear()
        assert unseen._needs_poll(_info(), None) is False

        assert api.cleared == [ADDRESS, ADDRESS, ADDRESS]

    def test_due_poll_keeps_the_advertisement_until_the_attempt(self):
        api.devices[ADDRESS] = object()
        coordinator = _coordinator()
        assert coordinator._needs_poll(_info(), None) is True
        assert coordinator._needs_poll(_info(), 60) is True
        assert api.cleared == []

    @pytest.mark.asyncio
    async def test_poll_stores_commands_and_firmware_then_drops_the_advertisement(self):
        device = object()
        _PollClient.results = [
            CommandResult("SAT_TEMP", "ieee", value=70.0),
            CommandResult("SW_VERSN", "text", value=" 1.2.3 "),
            CommandResult("MDPRTNUM", "text", error="OBJ_NOT_FOUND"),
        ]
        coordinator = _coordinator()
        with patch.object(coord_mod, "RheemBLEClient", _PollClient):
            data = await coordinator._async_poll(_info(device=device))

        assert set(data) == {"SAT_TEMP", "SW_VERSN", "MDPRTNUM"}
        assert data is coordinator.data
        client = _PollClient.instances[-1]
        assert client.ble_device is device
        assert client.equipment_type is EquipmentType.GAS_FURNACE
        assert api.cleared == [ADDRESS]
        entry_id, device_info = api.registry.created[0]
        assert entry_id == "entry-1"
        assert device_info.sw_version == "1.2.3"
        assert "hw_version" not in device_info._data
        assert device_info.model == "furnace"
        assert device_info.identifiers == {("rheem_ble", ADDRESS)}

    @pytest.mark.asyncio
    async def test_poll_uses_a_connectable_lookup_when_the_advertisement_is_not(self):
        looked_up = object()
        api.devices[ADDRESS] = looked_up
        _PollClient.results = [CommandResult("SAT_TEMP", "ieee", value=1.0)]
        coordinator = _coordinator()
        with patch.object(coord_mod, "RheemBLEClient", _PollClient):
            await coordinator._async_poll(_info(connectable=False, device=object()))
        assert _PollClient.instances[-1].ble_device is looked_up

    @pytest.mark.asyncio
    async def test_failed_poll_reports_reachability_and_still_drops_the_cache(self):
        _PollClient.error = OSError("radio")
        coordinator = _coordinator()
        with patch.object(coord_mod, "RheemBLEClient", _PollClient):
            with pytest.raises(RuntimeError, match="no connectable adapter") as raised:
                await coordinator._async_poll(_info())
        assert isinstance(raised.value.__cause__, OSError)
        assert api.cleared == [ADDRESS]
        assert coordinator.data is None

    @pytest.mark.asyncio
    async def test_poll_without_an_adapter_does_not_open_a_client(self):
        coordinator = _coordinator()
        with patch.object(coord_mod, "RheemBLEClient", _PollClient):
            with pytest.raises(RuntimeError, match="no connectable adapter") as raised:
                await coordinator._async_poll(_info(connectable=False, device=None))
        assert "No connectable adapter" in str(raised.value.__cause__)
        assert _PollClient.instances == []
        assert api.cleared == [ADDRESS]

    @pytest.mark.asyncio
    async def test_device_registry_failure_keeps_the_poll(self):
        api.registry.fail = True
        _PollClient.results = [CommandResult("SAT_TEMP", "ieee", value=68.0)]
        coordinator = _coordinator()
        with patch.object(coord_mod, "RheemBLEClient", _PollClient):
            data = await coordinator._async_poll(_info())
        assert data["SAT_TEMP"].value == 68.0
        assert api.cleared == [ADDRESS]


class TestStatusUpdates:
    def _coordinator(self):
        return _coordinator()

    def test_advertisement_changes_nothing(self):
        coordinator = self._coordinator()
        sensor = sensor_mod._sensor_update(coordinator, {})
        binary = binary_mod._binary_sensor_update(coordinator, {})
        assert sensor.entity_data == {}
        assert sensor.devices == {}
        assert binary.entity_data == {}

    def test_errors_are_left_out_and_a_closed_temperature_is_not_a_number(self):
        coordinator = self._coordinator()
        update = sensor_mod._sensor_update(
            coordinator,
            {
                "SAT_TEMP": CommandResult("SAT_TEMP", "ieee", value=72.54),
                "HTEXOTMP": CommandResult("HTEXOTMP", "text", value="Closed"),
                "HVACMODE": CommandResult("HVACMODE", "text", error="No response"),
            },
        )
        values = _by_command(update)
        assert values["SAT_TEMP"] == 72.5
        assert values["HTEXOTMP"] is None
        assert "HVACMODE" not in values

    def test_off_is_stored_and_an_error_does_not_replace_it(self):
        coordinator = self._coordinator()
        update = binary_mod._binary_sensor_update(
            coordinator,
            {
                "FLAMEPRS": CommandResult("FLAMEPRS", "ieee", value=0.0),
                "GASSTATE": CommandResult(
                    "GASSTATE", "text", error="No response received"
                ),
            },
        )
        values = _by_command(update)
        assert values["FLAMEPRS"] is False
        assert "GASSTATE" not in values


class TestConfigFlow:
    async def _user(self, user_input):
        flow = RheemBLEConfigFlow()
        flow.hass = SimpleNamespace()
        with patch.object(flow_mod, "RheemBLEClient", _DetectClient):
            result = await flow.async_step_user(user_input)
        return flow, result

    @pytest.mark.asyncio
    async def test_non_connectable_discovery_is_ignored(self):
        flow = RheemBLEConfigFlow()
        result = await flow.async_step_bluetooth(_info(connectable=False))
        assert result == {"type": "abort", "reason": "not_connectable"}

    @pytest.mark.asyncio
    async def test_no_scanner_aborts_before_a_typed_address_is_used(self):
        api.scanner_count = 0
        flow, result = await self._user({CONF_MAC_ADDRESS: ADDRESS})
        assert result == {"type": "abort", "reason": "no_scanner"}
        assert _DetectClient.instances == []

    @pytest.mark.asyncio
    async def test_invalid_mac_is_rejected_even_when_a_device_is_selected(self):
        flow, result = await self._user(
            {CONF_MAC_ADDRESS: " AA-BB-CC-DD-EE-FF ", CONF_DEVICE: ADDRESS}
        )
        assert result["errors"] == {CONF_MAC_ADDRESS: "invalid_mac"}
        assert _DetectClient.instances == []

    @pytest.mark.asyncio
    async def test_empty_choice_asks_for_a_device(self):
        flow, result = await self._user({})
        assert result["errors"] == {"base": "no_device"}

    @pytest.mark.asyncio
    async def test_unseen_address_does_not_open_a_client(self):
        flow, result = await self._user({CONF_MAC_ADDRESS: "aa:bb:cc:dd:ee:ff"})
        assert result["errors"] == {"base": "cannot_connect"}
        assert _DetectClient.instances == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize("equipment", [EquipmentType.HWH, EquipmentType.MWH])
    async def test_water_heaters_are_not_created(self, equipment):
        api.devices[ADDRESS] = object()
        _DetectClient.result = equipment
        flow, result = await self._user({CONF_MAC_ADDRESS: ADDRESS})
        assert result["errors"] == {"base": "unsupported_device"}
        assert not hasattr(flow, "created")

    @pytest.mark.asyncio
    async def test_unknown_equipment_and_radio_errors_do_not_create_an_entry(self):
        api.devices[ADDRESS] = object()
        _DetectClient.result = EquipmentType.UNKNOWN
        flow, result = await self._user({CONF_MAC_ADDRESS: ADDRESS})
        assert result["errors"] == {"base": "cannot_connect"}

        _DetectClient.result = BleakError("radio")
        flow, result = await self._user({CONF_MAC_ADDRESS: ADDRESS})
        assert result["errors"] == {"base": "cannot_connect"}

        _DetectClient.result = ValueError("unexpected")
        flow, result = await self._user({CONF_MAC_ADDRESS: ADDRESS})
        assert result["errors"] == {"base": "unknown"}
        assert not hasattr(flow, "created")

    @pytest.mark.asyncio
    async def test_furnace_entry_uses_the_uppercase_address(self):
        api.devices[ADDRESS] = object()
        flow, result = await self._user({CONF_MAC_ADDRESS: "aa:bb:cc:dd:ee:ff"})
        assert result["type"] == "create_entry"
        assert result["data"] == {
            "mac_address": ADDRESS,
            "equipment_type": "furnace",
        }
        assert result["title"] == f"Rheem furnace ({ADDRESS})"
        assert flow.unique_id == ADDRESS

    def test_discovery_skips_known_and_non_econet_devices(self):
        flow = RheemBLEConfigFlow()
        flow.hass = SimpleNamespace()
        flow._current_ids = {ADDRESS}
        api.discovered = [
            _info(name="Phone", address="11:22:33:44:55:66"),
            _info(name="EcoNet-A", address=ADDRESS),
            _info(name="EcoNet-B", address="22:33:44:55:66:77"),
        ]
        flow._collect_discovered_devices()
        flow._collect_discovered_devices()
        assert set(flow._discovered_devices) == {"22:33:44:55:66:77"}

    @pytest.mark.asyncio
    async def test_manual_setup_scans_once_when_nothing_is_cached(self):
        flow = RheemBLEConfigFlow()
        flow.hass = SimpleNamespace()

        def discover():
            if api.scans:
                return [_info(name="EcoNet-C", address="33:44:55:66:77:88")]
            return []

        api.discover = discover
        result = await flow.async_step_user(None)
        assert api.scans == 1
        assert set(flow._discovered_devices) == {"33:44:55:66:77:88"}
        assert result["step_id"] == "user"
        assert {field.key for field in result["data_schema"].fields} == {
            CONF_DEVICE,
            CONF_MAC_ADDRESS,
        }

        await flow.async_step_user(None)
        assert api.scans == 1

        empty = RheemBLEConfigFlow()
        empty.hass = SimpleNamespace()
        api.scans = 0
        api.discover = lambda: []
        await empty.async_step_user(None)
        await empty.async_step_user(None)
        assert api.scans == 1

        required = RheemBLEConfigFlow()
        schema = required._user_schema()
        assert {field.key for field in schema.fields} == {CONF_MAC_ADDRESS}


class TestEntryLifecycle:
    @pytest.mark.asyncio
    async def test_setup_polls_the_unique_id_and_both_platforms(self):
        entry = _Entry(
            ADDRESS,
            {"mac_address": "BB:BB:BB:BB:BB:BB", "equipment_type": "furnace"},
        )
        assert await async_setup_entry(_Hass(), entry) is True
        assert entry.runtime_data.address == ADDRESS
        assert entry.runtime_data.equipment_type is EquipmentType.GAS_FURNACE
        assert entry.runtime_data.started is True
        assert entry.platforms == [Platform.SENSOR, Platform.BINARY_SENSOR]

    @pytest.mark.asyncio
    async def test_setup_without_a_unique_id_uses_the_stored_mac(self):
        entry = _Entry(None, {"mac_address": ADDRESS, "equipment_type": "heat_pump"})
        await async_setup_entry(_Hass(), entry)
        assert entry.runtime_data.address == ADDRESS
        assert entry.runtime_data.equipment_type is EquipmentType.HEAT_PUMP

    @pytest.mark.asyncio
    async def test_removal_rediscovers_the_same_address(self):
        entry = _Entry(None, {"mac_address": ADDRESS, "equipment_type": "furnace"})
        await async_remove_entry(SimpleNamespace(), entry)
        assert api.rediscovered == [ADDRESS]

        empty = _Entry(None, {})
        await async_remove_entry(SimpleNamespace(), empty)
        assert api.rediscovered == [ADDRESS]


class TestDiagnostics:
    @pytest.mark.asyncio
    async def test_serial_and_mac_are_redacted_and_bytes_are_hex(self):
        coordinator = _coordinator()
        coordinator.data = {
            "SERIAL_N": CommandResult("SERIAL_N", "text", value="SECRET-SERIAL"),
            "DUMP": CommandResult("DUMP", "byte_stream", value=b"\x0a\xff"),
        }
        entry = SimpleNamespace(runtime_data=coordinator)
        diag = await diag_mod.async_get_config_entry_diagnostics(None, entry)
        assert diag["mac_address"] == "**REDACTED**"
        assert diag["equipment_type"] == "furnace"
        assert diag["commands"]["SERIAL_N"]["value"] == "**REDACTED**"
        assert diag["commands"]["DUMP"]["value"] == "0aff"
        assert "SECRET-SERIAL" not in str(diag)

    @pytest.mark.asyncio
    async def test_missing_poll_has_no_commands(self):
        coordinator = _coordinator()
        coordinator.data = None
        entry = SimpleNamespace(runtime_data=coordinator)
        diag = await diag_mod.async_get_config_entry_diagnostics(None, entry)
        assert diag["commands"] == {}
        assert diag["mac_address"] == "**REDACTED**"
