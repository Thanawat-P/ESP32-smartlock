#!/usr/bin/env python3
"""Exercise the real test tool's validator and opt-in guard; no network connections."""
import importlib.util
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOL = ROOT / 'scripts/mqtt_test.py'
spec = importlib.util.spec_from_file_location('mqtt_test', TOOL)
mqtt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mqtt)

def rejected(topic, payload):
    try:
        mqtt.validate('locker/01/' + topic, payload)
    except (ValueError, TypeError):
        return
    raise AssertionError('Invalid payload accepted')

def main():
    good = {'device_id': 'ESP32_LOCKER_01', 'weight_kg': -.00234567, 'timestamp': 123}
    assert mqtt.validate('locker/01/weight', json.dumps(good)) == good
    rejected('weight', '[]')
    rejected('weight', '{"device_id":"test","timestamp":123,"weight_kg":true}')
    rejected('weight', '{"device_id":"test","timestamp":123,"weight_kg":NaN}')
    rejected('temperature', '{"device_id":"test","timestamp":123}')
    rejected('motion', '{"ax":0,"ay":0,"az":9.3,"magnitude":9.3,"vibration_score":0,"timestamp":1}')
    assert mqtt.validate('locker/01/status', '{"status":"offline","boot_id":"test"}')['status'] == 'offline'
    for action in ('unlock', 'lock', 'buzzer'):
        result = subprocess.run([sys.executable, str(TOOL), '--action', action], capture_output=True, text=True)
        assert result.returncode == 2 and 'requires --allow-actuators' in result.stderr
    result = subprocess.run([sys.executable, str(TOOL), '--action', 'buzzer', '--allow-actuators'], capture_output=True, text=True)
    assert result.returncode == 2 and 'buzzer requires --state' in result.stderr
    print('MQTT tool: JSON/field validation and mandatory actuator opt-in: PASS (no network)')

if __name__ == '__main__':
    main()
