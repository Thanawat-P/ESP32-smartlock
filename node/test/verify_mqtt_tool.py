#!/usr/bin/env python3
"""Exercise the production MQTT tool's shared-v1 validator and command gate, no sockets."""
import importlib.util
import json
import pathlib
import subprocess
import sys
import contextlib
import io
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOL = ROOT / 'scripts/mqtt_test.py'
spec = importlib.util.spec_from_file_location('mqtt_test', TOOL)
mqtt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mqtt)
META = dict(schema_version=1, device_id='ESP32_LOCKER_01', locker_id='01',
            boot_id='0000000000000001', timestamp=120000)
STATUS = dict(META, status='online', contract_revision='shared-v1',
              command_session='0000000000000002', tamper_state='NORMAL',
              orientation_alert=False, temperature_alert=False, weight_alert=False,
              motion_valid=True, weight_valid=True, temperature_valid=True,
              outbox_dropped=0, publish_failures=0)


def validate(topic, payload):
    return mqtt.validate('locker/01/' + topic, json.dumps(payload))


def rejects(call):
    try:
        call()
    except (ValueError, TypeError):
        return
    raise AssertionError('Invalid payload/anchor accepted')


def simulated_cli(initial, action=False, mode='completed'):
    clock = [0.0]
    commands = []
    deliveries = list(initial)
    phases = []
    class FakeClient:
        def __init__(self, *args): pass
        def subscribe(self, topic): pass
        def send(self, *args): pass
        def close(self): pass
        def publish(self, topic, payload, retain=False):
            assert topic == 'locker/01/command' and not retain
            command = json.loads(payload);commands.append(command)
            phases.extend(['completed'] if mode == 'terminal_only' else ['accepted', mode])
        def message(self, timeout):
            clock[0] += .5
            if deliveries: return deliveries.pop(0)
            if phases:
                stage = phases.pop(0)
                if stage == 'missing': return None
                if stage == 'session_change':
                    phases.append('completed')
                    return 'locker/01/status', json.dumps(dict(STATUS, command_session='0000000000000003')), False
                c = commands[0]
                d = dict(META, command_id=c['command_id'], action=c['action'], status=stage,
                         reason='queued' if stage == 'accepted' else 'beep_finished', physical_confirmed=False)
                return 'locker/01/ack', json.dumps(d), False
            return None
    args = [str(TOOL), '--duration', '13']
    if action: args += ['--action','buzzer','--state','on','--duration-ms','250','--allow-actuators']
    error = None
    stream = io.StringIO()
    with patch.object(mqtt, 'Client', FakeClient), patch.object(mqtt.time, 'monotonic', lambda: clock[0]), patch.object(sys, 'argv', args), contextlib.redirect_stdout(stream):
        try: mqtt.main()
        except RuntimeError as exc: error = str(exc)
    return commands, error, stream.getvalue()


def main():
    for value in (-1.5310632, -.00001, 0, .00234567, 5.1, 10):
        d = dict(device_id=META['device_id'], weight_kg=value, timestamp=0)
        assert validate('weight', d) == d
    for value in (10.0001, True, float('nan'), float('inf'), float('-inf'), 10**400):
        rejects(lambda: validate('weight', dict(device_id=META['device_id'], weight_kg=value, timestamp=0)))
    for value in (-55, -10.1, 80.1, 125):
        validate('temperature', dict(device_id=META['device_id'], temperature_c=value, timestamp=0))
    for value in (-55.1, 125.1, False):
        rejects(lambda: validate('temperature', dict(device_id=META['device_id'], temperature_c=value, timestamp=0)))
    motion = dict(device_id=META['device_id'], timestamp=0, ax=100, ay=-100, az=0,
                  magnitude=141.421, vibration_score=131.615, dynamic_accel=None)
    validate('motion', motion)
    for key, value in (('ax', 100.01), ('magnitude', 175.01), ('vibration_score', -1), ('timestamp', True)):
        rejects(lambda: validate('motion', dict(motion, **{key: value})))
    validate('status', STATUS)
    validate('status', dict(status='offline', device_id=META['device_id'], boot_id=META['boot_id']))
    for key, value in (('contract_revision', 'old-v1'), ('orientation_alert', 0), ('boot_id', 'bad'), ('timestamp', True)):
        rejects(lambda: validate('status', dict(STATUS, **{key: value})))
    rejects(lambda: validate('status', {'status': 'online'}))
    anchor = mqtt.StatusAnchor()
    anchor.observe(STATUS, True, 10)
    rejects(lambda: anchor.command('unlock', now=10))
    anchor.observe(STATUS, False, 10)
    command = anchor.command('buzzer', 'on', 250, now=12, command_id='synthetic-beep')
    assert command['issued_at_ms'] == STATUS['timestamp']  # Exact conservative anchor, no extrapolation.
    assert command['ttl_ms'] == 5000 and command['duration_ms'] == 250
    rejects(lambda: anchor.command('unlock', now=12.001))
    rejects(lambda: anchor.command('unlock', now=9))
    for duration in (99, 1001, True, 250.0):
        rejects(lambda: anchor.command('buzzer', 'on', duration, now=11))
    rejects(lambda: anchor.command('buzzer', 'off', 250, now=11))
    rejects(lambda: anchor.command('lock', None, 250, now=11))
    for duration in (100, 1000):
        assert anchor.command('buzzer', 'on', duration, now=11)['duration_ms'] == duration
    anchor.observe(dict(status='offline'), False, 11)
    rejects(lambda: anchor.command('unlock', now=11))
    for source, (event, severity, unit) in mqtt.ALERT_MAP.items():
        for state in ('active', 'clear'):
            d = dict(META, event_id=1, source_event=source, event=event, severity=severity, state=state)
            if unit is None:
                d.update(sensor='hx711', reason='invalid_or_stale')
            else:
                d.update(value=3, threshold=3, unit=unit)
            validate('alert', d)
            rejects(lambda: validate('alert', dict(d, event_id=0)))
            rejects(lambda: validate('alert', dict(d, severity='invalid')))
    for action, status, reason in [('unlock','accepted','queued'), ('unlock','started','relay_active'),
        ('unlock','completed','pulse_finished'), ('buzzer','accepted','queued'),
        ('buzzer','started','buzzer_active'), ('buzzer','completed','beep_finished'),
        ('buzzer','cancelled','stopped_before_deadline'), ('lock','completed','output_commanded')]:
        d = dict(META, command_id='synthetic-1', action=action, status=status, reason=reason, physical_confirmed=False)
        validate('ack', d)
        rejects(lambda: validate('ack', dict(d, physical_confirmed=True)))
    for args, error in [(['--action','unlock'], 'requires --allow-actuators'),
                        (['--action','lock'], 'requires --allow-actuators'),
                        (['--action','buzzer','--allow-actuators'], 'buzzer requires --state'),
                        (['--duration-ms','250'], 'duration-ms only belongs'),
                        (['--action','lock','--allow-actuators','--duration-ms','250'], 'duration-ms only belongs')]:
        result = subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True)
        assert result.returncode == 2 and error in result.stderr, result.stderr
    live = ('locker/01/status', json.dumps(STATUS), False)
    commands, error, output = simulated_cli([live])
    assert not commands and error is None  # General validation defaults to passive.
    for initial in ([('locker/01/status', json.dumps(STATUS), True)],
                    [('locker/01/status', json.dumps(dict(STATUS, contract_revision='old')), False)],
                    [('locker/01/status', '{"status":"unlock_commanded"}', False)], []):
        commands, error, output = simulated_cli(initial, action=True)
        assert not commands and 'within 7 s' in error
    commands, error, output = simulated_cli([live], action=True)
    assert len(commands) == 1 and commands[0]['duration_ms'] == 250 and error is None and 'COMPLETED:' in output
    commands, error, output = simulated_cli([live], action=True, mode='terminal_only')
    assert len(commands) == 1 and error is None and 'COMPLETED:' in output
    for mode in ('missing', 'session_change'):
        commands, error, output = simulated_cli([live], action=True, mode=mode)
        assert len(commands) == 1 and 'uncertain' in error and 'COMPLETED:' not in output
    print('MQTT tool shared-v1: ranges/schema, 2000 ms conservative anchor, revision/retain gate, duration and opt-in: PASS (no network)')


if __name__ == '__main__':
    main()
