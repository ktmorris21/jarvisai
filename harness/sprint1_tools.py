"""Sprint 1 simulator only. Registry pattern adapted from Reinsmith.
No Pi, shell, device bridge, motor or cloud-management access.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from time import perf_counter
from typing import Literal
from uuid import uuid4
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from .sprint1_events import sqlite_store


def now():
    return datetime.now(timezone.utc).isoformat()


class Empty(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class SensorArgs(Empty):
    sensor: Literal['upper_lidar', 'lower_lidar', 'camera']


class TraceArgs(Empty):
    command_id: str = Field(pattern=r'^[a-f0-9]{32}$')


@dataclass(frozen=True)
class Tool:
    description: str
    arguments: type[BaseModel]

    def definition(self, name):
        return {'type': 'function', 'function': {'name': name,
                'description': self.description,
                'parameters': self.arguments.model_json_schema()}}


REGISTRY = {
    'get_robot_status': Tool('Inspect simulated body status; never real hardware.', Empty),
    'get_sensor_health': Tool('Inspect simulated sensor health and freshness.', SensorArgs),
    'get_command_trace': Tool('Read a retained historical simulated command outcome by command_id.', TraceArgs),
    'get_harness_status': Tool('Inspect harness status and session fault configuration.', Empty),
    'get_recent_events': Tool('List up to 20 recent simulated diagnostic events, oldest to newest. Historical events are not current sensor readings.', Empty),
}


class Simulator:
    def __init__(self, fault=None, store=None):
        self.store = store if store is not None else sqlite_store(":memory:")
        latest = self.store.recent(1)
        self.current = latest[-1] if latest else None
        if self.current is None or fault is not None:
            self.apply_fault(fault or 'none')

    @property
    def fault(self):
        return self.current['fault']

    @property
    def last_command(self):
        return self.current['command_id']

    @property
    def last_command_retained(self):
        return self.store.get(self.last_command) is not None

    def apply_fault(self, fault):
        # The operator changes the fixture. Repeated chat turns do not create probes.
        if self.current is not None and self.fault == fault:
            return
        status = {'none':'completed', 'timeout':'timed_out', 'unavailable':'failed',
                  'malformed':'unknown'}[fault]
        reason = {'none':'SIMULATED_OK', 'timeout':'SENSOR_TIMEOUT',
                  'unavailable':'SENSOR_UNAVAILABLE', 'malformed':'INVALID_RESULT'}[fault]
        event = {'command_id':uuid4().hex, 'status':status, 'reason_code':reason,
                 'source':'simulator', 'timestamp':now(), 'operation':'camera_probe',
                 'fault':fault}
        self.store.append(event)
        self.current = event

    def execute(self, name, args):
        if name == 'get_robot_status':
            return {'mode':'simulation', 'armed':False, 'physical_connection':False,
                    'last_command_id':self.last_command, 'last_command_retained':self.last_command_retained, 'fault':self.fault}
        if name == 'get_harness_status':
            return {'status':'running', 'body':'simulated', 'fault':self.fault}
        if name == 'get_recent_events':
            return {'events':self.store.recent()}
        if name == 'get_command_trace':
            return self.store.get(args.command_id) or {'status':'unknown', 'reason_code':'NOT_FOUND'}
        if name == 'get_sensor_health':
            if args.sensor == 'camera' and self.fault != 'none':
                return {'sensor':args.sensor, 'status':'unknown' if self.fault == 'malformed' else 'unavailable',
                        'fresh':False, 'age_seconds':None, 'last_command_id':self.last_command,
                        'reason_code':self.current['reason_code'], 'probe_timestamp':self.current['timestamp'],
                        'last_command_retained':self.last_command_retained}
            return {'sensor':args.sensor, 'status':'ok', 'fresh':True,
                    'age_seconds':0, 'simulated':True, 'observation_timestamp':now(),
                    **({'last_command_id':self.last_command, 'probe_timestamp':self.current['timestamp'], 'last_command_retained':self.last_command_retained} if args.sensor == 'camera' else {})}
        raise ValueError('Unregistered tool')


def execute_call(call, enabled, simulator):
    started = perf_counter()
    result = {'id':call['id'], 'name':call['name'], 'timestamp':now(), 'source':'simulator'}
    try:
        name = call['name']
        if name not in REGISTRY or name not in enabled:
            result.update(status='rejected', reason_code='TOOL_NOT_ENABLED')
        else:
            args = REGISTRY[name].arguments.model_validate_json(call['arguments'])
            output = simulator.execute(name, args)
            result.update(status='completed', result=output)
    except (ValidationError, ValueError, TypeError):
        result.update(status='rejected', reason_code='INVALID_ARGUMENTS')
    except Exception:
        result.update(status='failed', reason_code='DIAGNOSTIC_UNAVAILABLE')
    result['duration_ms'] = round((perf_counter()-started)*1000, 2)
    return result
