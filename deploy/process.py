"""Manage only the recorded Linux process, without a system service manager."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import time


def identity(pid):
    try:
        # comm may contain spaces and parentheses; fields after it begin at state.
        fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        if fields[0] in {'Z', 'X'}:
            return None
        boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        return f'{boot}:{fields[19]}'  # starttime (field 22); also safe across reboots.
    except (FileNotFoundError, ProcessLookupError):
        return None


def running(record):
    return bool(record and identity(record['pid']) == record['starttime'])


def read_record(path):
    try:
        record = json.loads(path.read_text())
        if not isinstance(record['pid'], int) or record['pid'] <= 1 or not record['starttime']:
            raise ValueError('invalid process record')
        return record
    except FileNotFoundError:
        return None


def stop(path, record, timeout=60):
    if not running(record):
        path.unlink(missing_ok=True)
        print('进程未运行')
        return 0
    try:
        os.kill(record['pid'], signal.SIGTERM)
    except ProcessLookupError:
        pass
    deadline = time.monotonic() + timeout
    while running(record):
        if time.monotonic() >= deadline:
            print('停止超时；保留进程记录，未强制结束。请检查运行日志。')
            return 1
        time.sleep(0.2)
    path.unlink(missing_ok=True)
    print('进程已停止')
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['start', 'stop', 'status'])
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--release', type=Path)
    parser.add_argument('--log', type=Path)
    # Command arguments follow a literal --; keep option parsing before it.
    import sys
    args_in = sys.argv[1:]
    split = args_in.index('--') if '--' in args_in else len(args_in)
    command = args_in[split + 1:]
    args = parser.parse_args(args_in[:split])
    record = read_record(args.state)
    if args.action == 'status':
        if running(record):
            print(f"运行中 PID={record['pid']}，版本={record['release']}")
            return 0
        print('未运行（没有有效的进程记录）')
        return 3
    if args.action == 'stop':
        return stop(args.state, record)
    if running(record):
        print(f"已运行 PID={record['pid']}")
        return 0
    if not command or not args.release or not args.log:
        parser.error('start requires --release, --log and -- command')
    args.state.parent.mkdir(parents=True, exist_ok=True)
    args.log.parent.mkdir(parents=True, exist_ok=True)
    with args.log.open('ab', buffering=0) as log:
        child = subprocess.Popen(command, cwd=args.release / 'backend', stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=log, start_new_session=True, close_fds=True)
    try:
        birth = identity(child.pid)
        if not birth or child.poll() is not None:
            raise RuntimeError('启动进程立即退出，请查看运行日志')
        record = {'pid': child.pid, 'starttime': birth, 'release': str(args.release)}
        temporary = args.state.with_suffix('.tmp')
        temporary.write_text(json.dumps(record))
        temporary.replace(args.state)
    except BaseException:
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=60)
        raise
    print(f'已启动 PID={child.pid}，等待健康检查')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
