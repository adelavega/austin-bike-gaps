"""Configuration loading and project path helpers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "study_area.yaml"


@dataclass(frozen=True)
class StudyConfig:
    root: Path
    raw: dict[str, Any]

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        """Return (west, south, east, north) in EPSG:4326."""
        b = self.raw["study_area"]["bbox"]
        return (float(b[0]), float(b[1]), float(b[2]), float(b[3]))

    @property
    def metric_crs(self) -> str:
        return str(self.raw["study_area"]["metric_crs"])

    @property
    def geographic_crs(self) -> str:
        return str(self.raw["study_area"]["geographic_crs"])

    @property
    def state_fips(self) -> str:
        return str(self.raw["study_area"]["state_fips"])

    @property
    def county_fips(self) -> list[str]:
        return [str(c) for c in self.raw["study_area"]["county_fips"]]

    @property
    def county_geoids(self) -> list[str]:
        return [f"{self.state_fips}{c}" for c in self.county_fips]

    @property
    def raw_dir(self) -> Path:
        return self.root / self.raw["paths"]["raw"]

    @property
    def processed_dir(self) -> Path:
        return self.root / self.raw["paths"]["processed"]

    @property
    def outputs_dir(self) -> Path:
        return self.root / self.raw["paths"]["outputs"]

    @property
    def datasets(self) -> dict[str, Any]:
        return self.raw["datasets"]


def is_current(output: Path, *inputs: Path) -> bool:
    """True if ``output`` exists and is newer than every input, so a saved result can be reused."""
    return output.exists() and all(output.stat().st_mtime >= p.stat().st_mtime for p in inputs)


def load_config(config_path: Path = DEFAULT_CONFIG_PATH) -> StudyConfig:
    with config_path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return StudyConfig(root=PROJECT_ROOT, raw=data)
