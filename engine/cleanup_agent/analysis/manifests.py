"""Read declared dependencies from the manifests of an uploaded project. All input is untrusted."""
from __future__ import annotations

import posixpath
import re
import tomllib

from .imports import loads_relaxed

MANIFEST_NAMES = {"package.json", "pyproject.toml", "composer.json", "pom.xml", "build.gradle", "build.gradle.kts", "Pipfile"}
MAX_MANIFEST_BYTES = 512 * 1024

# Python packages whose import name differs from the name they are installed by
IMPORT_NAMES = {
    "pyyaml": "yaml", "pillow": "pil", "beautifulsoup4": "bs4", "scikit-learn": "sklearn", "opencv-python": "cv2",
    "opencv-python-headless": "cv2", "python-dateutil": "dateutil", "python-dotenv": "dotenv", "python-multipart": "multipart",
    "psycopg2-binary": "psycopg2", "djangorestframework": "rest_framework", "django-cors-headers": "corsheaders",
    "pyjwt": "jwt", "python-jose": "jose", "mysqlclient": "mysqldb", "attrs": "attr", "pymupdf": "fitz",
    "google-generativeai": "google", "google-cloud-storage": "google", "protobuf": "google", "pyserial": "serial",
    "python-docx": "docx", "python-pptx": "pptx", "faiss-cpu": "faiss", "setuptools": "pkg_resources",
    "discord.py": "discord", "pycryptodome": "crypto", "pyopenssl": "openssl", "gitpython": "git", "pywin32": "win32api",
}

FRAMEWORKS = {
    "react": "React", "next": "Next.js", "vue": "Vue", "nuxt": "Nuxt", "@angular/core": "Angular", "svelte": "Svelte",
    "express": "Express", "fastify": "Fastify", "@nestjs/core": "NestJS", "koa": "Koa", "electron": "Electron",
    "react-native": "React Native", "vite": "Vite", "tailwindcss": "Tailwind CSS", "prisma": "Prisma", "@prisma/client": "Prisma",
    "mongoose": "Mongoose", "jest": "Jest", "vitest": "Vitest", "@playwright/test": "Playwright",
    "django": "Django", "flask": "Flask", "fastapi": "FastAPI", "streamlit": "Streamlit", "sqlalchemy": "SQLAlchemy",
    "celery": "Celery", "pandas": "pandas", "numpy": "NumPy", "torch": "PyTorch", "tensorflow": "TensorFlow",
    "scikit-learn": "scikit-learn", "sklearn": "scikit-learn", "pytest": "pytest", "langchain": "LangChain",
    "openai": "OpenAI SDK", "anthropic": "Anthropic SDK", "groq": "Groq SDK",
    "laravel/framework": "Laravel", "symfony/framework-bundle": "Symfony", "phpunit/phpunit": "PHPUnit",
    "org.springframework": "Spring", "org.springframework.boot": "Spring Boot", "org.junit.jupiter": "JUnit", "junit": "JUnit",
    "org.hibernate": "Hibernate",
}


def is_manifest(path: str) -> bool:
    name = posixpath.basename(path)
    return name in MANIFEST_NAMES or re.fullmatch(r"requirements[\w.-]{0,40}\.txt", name) is not None


def parse_manifest(path: str, text: str) -> tuple[list[dict], dict]:
    """Returns (dependencies, extra). `extra` holds package.json name/main/bin/scripts and descriptions."""
    name = posixpath.basename(path)
    try:
        if name == "package.json":
            return _package_json(path, text)
        if name == "composer.json":
            data = _dict(loads_relaxed(text))
            deps = [_dep(path, "php", n, v, dev) for key, dev in (("require", False), ("require-dev", True))
                    for n, v in _dict(data.get(key)).items() if "/" in n]
            return deps, {"description": _str(data.get("description"))}
        if name in ("pyproject.toml", "Pipfile"):
            return _toml(path, tomllib.loads(text))
        if name == "pom.xml":
            return _pom(path, text), {}
        if name.startswith("build.gradle"):
            pattern = r"\b(\w*[iI]mplementation|api|compileOnly|runtimeOnly)\b[\s(]{1,20}['\"]([\w.\-]+):([\w.\-]+)(?::([\w.\-]+))?"
            return [_dep(path, "java", f"{m[2]}:{m[3]}", m[4], m[1].startswith("test"))
                    for m in re.finditer(pattern, text)], {}
        return _requirements(path, text), {}
    except (ValueError, RecursionError, TypeError, AttributeError):
        return [], {}


def import_key(dep: dict) -> str:
    """The name to compare with import statements."""
    n = dep["name"].lower()
    return IMPORT_NAMES.get(n, n.replace("-", "_")) if dep["ecosystem"] == "python" else n


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _str(v) -> str:
    return v.strip()[:500] if isinstance(v, str) else ""


def _dep(path: str, ecosystem: str, name: str, version, dev: bool) -> dict:
    return {"name": str(name)[:120], "version": _str(version)[:60], "dev": dev, "ecosystem": ecosystem, "manifest": path}


def _package_json(path: str, text: str) -> tuple[list[dict], dict]:
    data = _dict(loads_relaxed(text))
    deps = [_dep(path, "javascript", n, v, key == "devDependencies")
            for key in ("dependencies", "peerDependencies", "optionalDependencies", "devDependencies")
            for n, v in _dict(data.get(key)).items()]
    raw_bin = data.get("bin")
    bins = [raw_bin] if isinstance(raw_bin, str) else [v for v in _dict(raw_bin).values() if isinstance(v, str)]
    scripts = {k: v[:300] for k, v in _dict(data.get("scripts")).items() if isinstance(v, str)}
    return deps, {"name": _str(data.get("name")), "description": _str(data.get("description")),
                  "main": _str(data.get("main")), "bin": bins, "scripts": scripts}


def _requirement(path: str, line: str, dev: bool) -> dict | None:
    m = re.match(r"\s*([A-Za-z0-9][\w.\-]*)\s*(?:\[[^\]]*\])?\s*([^;#]*)", line)
    return _dep(path, "python", m[1], m[2], dev) if m else None


def _requirements(path: str, text: str) -> list[dict]:
    dev = re.search(r"dev|test", posixpath.basename(path)) is not None
    lines = (ln.strip() for ln in text.splitlines())
    found = (_requirement(path, ln, dev) for ln in lines if ln and ln[0] not in "#-" and "://" not in ln.split("#")[0].split("@")[0])
    return [d for d in found if d]


def _toml(path: str, data: dict) -> tuple[list[dict], dict]:
    project, tool = _dict(data.get("project")), _dict(data.get("tool"))
    deps: list[dict | None] = []
    for line in project.get("dependencies") or []:
        deps.append(_requirement(path, str(line), False))
    groups = list(_dict(project.get("optional-dependencies")).values()) + list(_dict(data.get("dependency-groups")).values())
    for group in groups:
        deps += [_requirement(path, line, True) for line in group if isinstance(line, str)]
    poetry = _dict(tool.get("poetry"))
    tables = [(_dict(poetry.get("dependencies")), False), (_dict(poetry.get("dev-dependencies")), True),
              (_dict(data.get("packages")), False), (_dict(data.get("dev-packages")), True)]
    tables += [(_dict(_dict(g).get("dependencies")), True) for g in _dict(poetry.get("group")).values()]
    for table, dev in tables:
        for n, v in table.items():
            if n.lower() != "python":
                deps.append(_dep(path, "python", n, v if isinstance(v, str) else _dict(v).get("version"), dev))
    return [d for d in deps if d], {"description": _str(project.get("description") or poetry.get("description"))}


def _pom(path: str, text: str) -> list[dict]:
    def tag(block: str, name: str) -> str:
        a = block.find(f"<{name}>")
        b = block.find(f"</{name}>", a)
        return block[a + len(name) + 2:b].strip() if 0 <= a < b else ""

    deps = []
    for block in text.split("<dependency>")[1:]:
        block = block.split("</dependency>", 1)[0][:4000]
        group, artifact = tag(block, "groupId"), tag(block, "artifactId")
        if group and artifact:
            deps.append(_dep(path, "java", f"{group}:{artifact}", tag(block, "version"), tag(block, "scope") == "test"))
    return deps
