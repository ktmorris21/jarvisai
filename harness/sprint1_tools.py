"""Sprint 1 simulator only. Registry pattern adapted from Reinsmith.
No Pi, shell, device bridge, motor or cloud-management access.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from time import perf_counter
from typing import Literal
from uuid import uuid4
from pydantic import BaseModel, ConfigDict, Field, ValidationError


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
    'get_command_trace': Tool('Read a simulated command outcome by command_id.', TraceArgs),
    'get_harness_status': Tool('Inspect harness status and session fault configuration.', Empty),
    'get_recent_events': Tool('List bounded simulated diagnostic events.', Empty),
}


class Simulator:
    def __init__(self, fault='none'):
        self.fault = fault
        self.events = []
        self.last_command = uuid4().hex
        status = {'none':'completed', 'timeout':'timed_out', 'unavailable':'failed',
                  'malformed':'unknown'}[fault]
        reason = {'none':'SIMULATED_OK', 'timeout':'SENSOR_TIMEOUT',
                  'unavailable':'SENSOR_UNAVAILABLE', 'malformed':'INVALID_RESULT'}[fault]
        self.events.append({'command_id': self.last_command, 'status': status,
                            'reason_code': reason, 'source': 'simulator',
                            'timestamp': now(), 'operation': 'camera_probe'})

    def execute(self, name, args):
        if name == 'get_robot_status':
            return {'mode':'simulation', 'armed':False, 'physical_connection':False,
                    'last_command_id':self.last_command}
        if name == 'get_harness_status':
            return {'status':'running', 'body':'simulated', 'fault':self.fault}
        if name == 'get_recent_events':
            return {'events':self.events[-20:]}
        if name == 'get_command_trace':
            return next((e for e in self.events if e['command_id'] == args.command_id),
                        {'status':'unknown', 'reason_code':'NOT_FOUND'})
        if name == 'get_sensor_health':
            if args.sensor == 'camera' and self.fault != 'none':
                return {'sensor':args.sensor, 'status':'unknown' if self.fault == 'malformed' else 'unavailable',
                        'fresh':False, 'age_seconds':None, 'last_command_id':self.last_command,
                        'reason_code':self.events[0]['reason_code']}
            return {'sensor':args.sensor, 'status':'ok', 'fresh':True,
                    'age_seconds':0, 'simulated':True}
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
    result['duration_ms'] = round((perf_counter()-started)*1000, 2)
    return result
