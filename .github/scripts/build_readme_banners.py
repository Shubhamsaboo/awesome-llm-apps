"""Bundle each original SVG pair for GitHub and Markdown mirrors.

Run python3 .github/scripts/build_readme_banners.py after editing the originals.
An embedded SVG inherits its host page's color scheme. Each renderer only needs
one img tag, even if it ignores GitHub-specific link fragments.
"""

from pathlib import Path
import re
import xml.etree.ElementTree as ET

GALLERY = Path(__file__).resolve().parents[2] / "docs/gallery"
ORIGINALS = GALLERY / "editorial-1610"
OUTPUT = GALLERY / "adaptive"
THEME = """<style>
  .night { display: none }
  @media (prefers-color-scheme: dark) {
    .day { display: none }
    .night { display: inline }
  }
</style>"""


def bundle(light: Path, dark: Path) -> str:
    day, night = (p.read_text(encoding="utf-8") for p in (light, dark))
    # Share the canvas, accessible title and description. Scope the dark IDs
    # so gradients, masks and responsive styles target their own artwork.
    header, day_body = day.split("</desc>", 1)
    dark_header, night_body = night.split("</desc>", 1)
    if header != dark_header:
        raise ValueError(f"Different canvas or labels for {light} and {dark}")
    for identifier in re.findall(r'\bid="([^"]+)"', night_body):
        night_body = night_body.replace(f'id="{identifier}"', f'id="night-{identifier}"')
        night_body = re.sub(rf'#{re.escape(identifier)}(?=[){{])', f'#night-{identifier}', night_body)
    svg = "\n".join([
        header + "</desc>", THEME,
        '<g class="day">', day_body.strip().removesuffix("</svg>"), "</g>",
        '<g class="night">', night_body.strip().removesuffix("</svg>"), "</g>",
        "</svg>", "",
    ])
    ET.fromstring(svg)
    return svg


if __name__ == "__main__":
    OUTPUT.mkdir(exist_ok=True)
    pairs = [(ORIGINALS / "awesome-llm-apps-light-150k.svg", ORIGINALS / "awesome-llm-apps-150k.svg")]
    for dark in sorted((ORIGINALS / "editorial").glob("*.svg")):
        pairs.append((ORIGINALS / "editorial-light" / dark.name, dark))
    for light, dark in pairs:
        (OUTPUT / dark.name).write_text(bundle(light, dark), encoding="utf-8")
