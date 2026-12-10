# License audit — issue #4

Status: preliminary repository audit; not legal clearance for distribution.

## Inherited source

The original LICENSE contained MIT, copyright (c) 2020 Nodedge; it is preserved in LICENSES/MIT.txt. AUTHORS.rst credits Anthony De Bortoli and Enrica Soria. Preserve LICENSE.fr, LICENSE.en, AUTHORS.rst, NOTICE.md, source-level notices and Git history. The maintainer approved CeCILL-C 1.0 for the derivative in ADR-0019. Existing MIT grants and third-party rights remain intact.

## Direct runtime dependencies

The following inventory matches pyproject.toml and the historical docs_sphinx/source/licenses.rst entries. Labels are historical metadata, not independent verification of the exact wheel license texts.

| Package | Version | Historical license | Review |
|---|---|---|---|
| asammdf | 7.3.18 | LGPLv3+ | Copyleft distribution obligations |
| coloredlogs | 15.0.1 | MIT | Preserve notices |
| npTDMS | 1.7.1 | LGPL (version to verify) | Copyleft distribution obligations |
| numpy | 1.26.2 | BSD | Bundled native libraries |
| pandas | 2.1.4 | BSD | Preserve notices |
| pyqtconsole | 1.2.3 | MIT | Preserve notices |
| pyqtgraph | 0.13.3 | MIT | Preserve notices |
| PySide6 | 6.6.1 | LGPL / proprietary alternatives | Verify exact Qt modules and terms |
| PyYAML | 6.0.1 | MIT | Bundled native code |
| scipy | 1.11.4 | BSD | Bundled native libraries |
| tables | 3.9.2 | BSD | HDF5 and compression libraries |

The historical inventory is not the current dependency closure. Review pdm.lock and installed distributions for each supported platform. Development-only tools are distinct from shipped components; PyInstaller bootloader and its exception require separate review for executables.

## Assets: unresolved release blocker

resources/format_icons_files.py explicitly strips the prefix icons8-; resources/change_icons_color.py recolors icons. This is evidence of possible Icons8 provenance, not proof of permission or of provenance for every icon. No asset-specific license was identified in the repository tree. Inventory resources/black_icons, resources/white_icons, logos, backgrounds, documentation images and example datasets (including TDMS). Obtain original license/permission and attribution requirements or replace assets with documented permissively licensed alternatives. Do not assume root MIT covers third-party artwork. See https://icons8.com/license for terms to verify against acquisition history.

## Qt and native distribution

Review Qt's LGPL/GPL/commercial alternatives and module-specific terms: https://www.qt.io/licensing/open-source-lgpl-obligations . For LGPL distribution, assess notices, corresponding library source availability, replacement/relinking rights and reverse-engineering allowances. A one-file PyInstaller executable must be evaluated against those requirements; do not assume dynamic linking alone establishes compliance. Inspect bundled BLAS, HDF5, compression libraries and other native components. Preserve their license texts. Future Astro and SMP integrations require independent review; they are not current runtime dependencies.

## Release gate

- [x] Identify original project license and credits.
- [x] Inventory direct runtime dependencies from repository evidence.
- [x] Identify asset provenance risk and native distribution risks.
- [ ] Verify exact installed wheel license texts and transitive dependencies on each target platform.
- [ ] Resolve asset and example dataset provenance.
- [ ] Inspect actual wheel and executable contents and collect third-party notices.
- [ ] Confirm distribution obligations and obtain legal review where necessary.

Do not publish release artifacts until unresolved distribution risks are addressed. This document does not establish legal compliance.
