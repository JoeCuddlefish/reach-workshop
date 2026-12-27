//! Builds the VS Code extension's file, reach-workshop-<version>.vsix, without any npm tools. A .vsix is a zip with a manifest, and the
//! extension under extension/.
use crate::config::root;
use crate::util::{At, Result, files_below, inside, name, plain, posix, read_text};
use crate::{bail, util};
use flate2::{Compression, Crc, write::DeflateEncoder};
use serde_json::Value;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};

const INCLUDE: [&str; 8] = ["package.json", "extension.js", "README.md", "language-configuration.json", "lib", "syntaxes", "schemas", "media"];

const CONTENT_TYPES: &str = r#"<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension=".json" ContentType="application/json"/>
<Default Extension=".vsixmanifest" ContentType="text/xml"/>
<Default Extension=".js" ContentType="application/javascript"/>
<Default Extension=".md" ContentType="text/markdown"/>
<Default Extension=".svg" ContentType="image/svg+xml"/>
</Types>
"#;

fn manifest(pkg: &Value) -> String {
    let text = |v: &Value| plain(v).replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;").replace('"', "&quot;");
    let all = |v: &Value| util::list(v).iter().map(text).collect::<Vec<_>>().join(",");
    format!(r#"<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011" xmlns:d="http://schemas.microsoft.com/developer/vsx-schema-design/2011">
  <Metadata>
    <Identity Language="en-US" Id="{}" Version="{}" Publisher="{}" />
    <DisplayName>{}</DisplayName>
    <Description xml:space="preserve">{}</Description>
    <Tags>{}</Tags>
    <Categories>{}</Categories>
    <GalleryFlags>Public</GalleryFlags>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{}" />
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
"#, text(&pkg["name"]), text(&pkg["version"]), text(&pkg["publisher"]), text(&pkg["displayName"]), text(&pkg["description"]), all(&pkg["keywords"]), all(&pkg["categories"]), text(&pkg["engines"]["vscode"]))
}

/// A zip file's bytes.
fn zip(files: &[(String, Vec<u8>)]) -> Result<Vec<u8>> {
    const DATE: u16 = 1 << 5 | 1; // 1 January 1980, so the same files always give the same zip
    let (mut out, mut index) = (Vec::new(), Vec::new());
    for (name, data) in files {
        let mut crc = Crc::new();
        crc.update(data);
        let mut e = DeflateEncoder::new(Vec::new(), Compression::default());
        e.write_all(data)?;
        let packed = e.finish()?;
        let at = out.len() as u32;
        // Needs version 2.0, UTF-8 names, deflated.
        let mut about = Vec::new();
        [20u16, 0x800, 8, 0, DATE].iter().for_each(|v| about.extend(v.to_le_bytes()));
        [crc.sum(), packed.len() as u32, data.len() as u32].iter().for_each(|v| about.extend(v.to_le_bytes()));
        about.extend((name.len() as u16).to_le_bytes());
        about.extend([0, 0]);
        out.extend([b"PK\x03\x04", &about[..], name.as_bytes(), &packed].concat());
        index.extend([b"PK\x01\x02\x14\0", &about[..], &[0; 10], &at.to_le_bytes(), name.as_bytes()].concat());
    }
    let (count, start) = ((files.len() as u16).to_le_bytes(), out.len() as u32);
    out.extend_from_slice(&index);
    out.extend([b"PK\x05\x06\0\0\0\0", &count[..], &count, &(index.len() as u32).to_le_bytes(), &start.to_le_bytes(), &[0, 0]].concat());
    Ok(out)
}

/// Builds it into a folder, and returns the file.
pub fn build(folder: &Path) -> Result<PathBuf> {
    let from = root().join(r"vscode\reach-workshop");
    let pkg: Value = serde_json::from_str(&read_text(&from.join("package.json"))?)?;
    let title = &pkg["contributes"]["viewsContainers"]["activitybar"][0]["title"]; // the sidebar shows the version
    if *title != format!("Reach Workshop {}", plain(&pkg["version"])) {
        bail!("The sidebar's title is {title}, but the version is {}: change both in package.json.", pkg["version"]);
    }
    let mut files = vec![("[Content_Types].xml".to_string(), CONTENT_TYPES.into()), ("extension.vsixmanifest".into(), manifest(&pkg).into_bytes())];
    for p in INCLUDE.map(|i| from.join(i)) {
        for f in if p.is_dir() { files_below(&p) } else { vec![p] } {
            files.push((format!("extension/{}", posix(&inside(&f, &from).unwrap_or_default())), fs::read(&f).at(&f)?));
        }
    }
    for f in ["LICENSE.md", "THIRD-PARTY.md"].map(|n| root().join(n)).into_iter().filter(|f| f.is_file()) {
        files.push((format!("extension/{}", name(&f)), fs::read(&f).at(&f)?));
    }
    fs::create_dir_all(folder).at(folder)?;
    let out = folder.join(format!("{}-{}.vsix", plain(&pkg["name"]), plain(&pkg["version"])));
    fs::write(&out, zip(&files)?).at(&out)?;
    Ok(out)
}
