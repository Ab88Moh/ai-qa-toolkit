"""Seeded-defect module for the static analysis benchmark. Lines marked DEFECT contain a planted issue."""
import os  # DEFECT unused import
import json


def load(path, cache={}):  # DEFECT mutable default argument
    if path in cache:
        return cache[path]
    try:
        with open(path) as f:
            data = json.load(f)
    except:  # DEFECT bare except
        data = None
    cache[path] = data
    return data


def total(items):
    result = 0
    unused = len(items)  # DEFECT unused variable
    for it in items:
        if it == None:  # DEFECT comparison to None
            continue
        result += it
    return result + missing_name  # DEFECT undefined name


def total(items):  # DEFECT redefined function
    return sum(items)
