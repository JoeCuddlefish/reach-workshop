"""Builds reach-workshop-<version>.vsix without any npm tools. A .vsix is a zip holding a manifest
and the extension under extension/. Usage: python scripts/package.py [output folder]"""
import json
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
INCLUDE = ["package.json", "extension.js", "README.md", "language-configuration.json", "lib", "syntaxes", "schemas", "media"]

CONTENT_TYPES = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension=".json" ContentType="application/json"/>
<Default Extension=".vsixmanifest" ContentType="text/xml"/>
<Default Extension=".js" ContentType="application/javascript"/>
<Default Extension=".md" ContentType="text/markdown"/>
<Default Extension=".svg" ContentType="image/svg+xml"/>
</Types>
"""


def manifest(pkg):
    e = lambda s: escape(str(s), {'"': "&quot;"})
    return f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011" xmlns:d="http://schemas.microsoft.com/developer/vsx-schema-design/2011">
  <Metadata>
    <Identity Language="en-US" Id="{e(pkg['name'])}" Version="{e(pkg['version'])}" Publisher="{e(pkg['publisher'])}" />
    <DisplayName>{e(pkg['displayName'])}</DisplayName>
    <Description xml:space="preserve">{e(pkg['description'])}</Description>
    <Tags>{e(','.join(pkg.get('keywords', [])))}</Tags>
    <Categories>{e(','.join(pkg.get('categories', [])))}</Categories>
    <GalleryFlags>Public</GalleryFlags>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{e(pkg['engines']['vscode'])}" />
      <Property Id="Microsoft.VisualStudio.Code.ExtensionDependencies" Value="" />
      <Property Id="Microsoft.VisualStudio.Code.ExtensionPack" Value="" />
      <Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="workspace" />
      <Property Id="Microsoft.VisualStudio.Code.LocalizedLanguages" Value="" />
    </Properties>
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code" />
  </Installation>
  <Dependencies />
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true" />
    <Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true" />
  </Assets>
</PackageManifest>
"""


def main(out_dir):
    pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    title = pkg["contributes"]["viewsContainers"]["activitybar"][0]["title"]  # the sidebar shows the version
    if title != f"Reach Workshop {pkg['version']}":
        sys.exit(f"The sidebar's title is \"{title}\", but the version is {pkg['version']}: change both in package.json.")
    out = Path(out_dir) / f"{pkg['name']}-{pkg['version']}.vsix"
    out.parent.mkdir(parents=True, exist_ok=True)
    files = []
    for item in INCLUDE:
        p = ROOT / item
        files += [f for f in sorted(p.rglob("*")) if f.is_file()] if p.is_dir() else [p]
    licenses = [f for f in (ROOT.parents[1] / "LICENSE.md", ROOT.parents[1] / "THIRD-PARTY.md") if f.is_file()]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("extension.vsixmanifest", manifest(pkg))
        for f in files:
            z.write(f, "extension/" + f.relative_to(ROOT).as_posix())
        for f in licenses:
            z.write(f, "extension/" + f.name)
    print(f"{out} ({len(files) + len(licenses)} files, {out.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ROOT / "dist")
