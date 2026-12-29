"""Read closed JSONL streams without importing the simulator."""
import json


def records(path):
    with path.open() as file:
        for line in file:
            yield json.loads(line)
