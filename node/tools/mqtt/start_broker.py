#!/usr/bin/env python3
"""Start/stop an isolated development Mosquitto; never alters system services."""
import argparse, ipaddress, os, pathlib, shutil, signal, subprocess
ROOT=pathlib.Path(__file__).resolve().parents[2]
STATE=ROOT/'.local/mqtt'
def main():
 p=argparse.ArgumentParser();p.add_argument('--bind',default='127.0.0.1');p.add_argument('--port',type=int,default=18884);p.add_argument('--password-file',type=pathlib.Path);p.add_argument('--acl-file',type=pathlib.Path);p.add_argument('--stop',action='store_true');a=p.parse_args()
 STATE.mkdir(parents=True,exist_ok=True);pidfile=STATE/'broker.pid';conf=STATE/'mosquitto.conf'
 if a.stop:
  if not pidfile.exists(): print('No managed broker PID');return
  pid=int(pidfile.read_text());cmd=subprocess.run(['ps','-p',str(pid),'-o','command='],capture_output=True,text=True).stdout
  if 'mosquitto' in cmd and str(conf) in cmd:os.kill(pid,signal.SIGTERM);print('Stopped managed broker')
  else:print('Stale PID; no unrelated process was signalled')
  pidfile.unlink();return
 binary=shutil.which('mosquitto') or ('/opt/homebrew/sbin/mosquitto' if pathlib.Path('/opt/homebrew/sbin/mosquitto').exists() else None)
 if not binary:raise SystemExit('Install: brew install mosquitto')
 address=ipaddress.ip_address(a.bind)
 if address.is_unspecified or not (address.is_private or address.is_loopback):raise SystemExit('Bind a specific private LAN or loopback address; never 0.0.0.0/public IP')
 if not 1024<=a.port<=65535:raise SystemExit('Use an unprivileged port 1024..65535')
 if not address.is_loopback and not a.password_file:raise SystemExit('LAN mode requires --password-file and a trusted network')
 for f in (a.password_file,a.acl_file):
  if f and not f.is_file():raise SystemExit('Credential/ACL file does not exist')
 if pidfile.exists():raise SystemExit('Managed PID already exists; use --stop before starting')
 lines=[f'listener {a.port} {address}','persistence false','allow_anonymous '+('false' if a.password_file else 'true')]
 if a.password_file:lines.append('password_file '+str(a.password_file.resolve()))
 if a.acl_file:lines.append('acl_file '+str(a.acl_file.resolve()))
 conf.write_text('\n'.join(lines)+'\n');os.chmod(conf,0o600)
 with (STATE/'broker.log').open('ab') as log:
  proc=subprocess.Popen([binary,'-c',str(conf),'-v'],stdout=log,stderr=log,start_new_session=True)
 import time;time.sleep(.3)
 if proc.poll() is not None:raise SystemExit('Broker exited; inspect .local/mqtt/broker.log (port may already be used)')
 pidfile.write_text(str(proc.pid));print(f'Managed broker listening on {address}:{a.port}; logs: .local/mqtt/broker.log')
if __name__=='__main__':main()
