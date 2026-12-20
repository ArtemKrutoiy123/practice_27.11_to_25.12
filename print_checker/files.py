import json
import os

def read_json(path):
    if not os.path.isfile(path):
        return {}, ""
    try:
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError) as error:
        return {}, str(error)
    if isinstance(data, dict):
        return data, ""
    return {}, "Ожидался JSON-словарь."

def write_json(path, data):
    temporary = f"{path}.{os.getpid()}.tmp"
    try:
        with open(temporary, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
        os.replace(temporary, path)
    except OSError as error:
        return str(error)
    return ""
