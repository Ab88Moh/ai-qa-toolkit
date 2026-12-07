"""Small, clean sample project for the CI/CD benchmark: every tool runs the same install, lint and test."""


def add(a: int, b: int) -> int:
    return a + b


def is_adult(age: int) -> bool:
    if age < 0:
        raise ValueError("age must not be negative")
    return age >= 18
