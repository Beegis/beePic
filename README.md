# beePic

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25480940.svg)](https://doi.org/10.5281/zenodo.25480940)

**Georeferenced field photographs in QGIS** – part of [BeeGis](https://beegis.it), a free suite of QGIS plugins for geological field mapping.

beePic creates a point layer for field photographs: photos can be placed from their EXIF position, synchronised by date and time with a GPX track, or added by clicking on the map with azimuth, dip and a coloured view cone. It includes an editable table with thumbnails (lasso selection) and a PDF photobook.

## Requirements
- QGIS 3.40 or later (tested on QGIS 3.40 and 3.44 LTR)
- Windows, macOS or Linux; a tablet PC with GPS is recommended in the field

## Installation
1. Download `beePic-2.0.1.zip` from the [Releases](https://github.com/Beegis/beePic/releases) page (or from [beegis.it](https://beegis.it)).
2. In QGIS: *Plugins > Manage and Install Plugins > Install from ZIP*, choose the file and press *Install Plugin*.
3. Save the QGIS project (.qgz) before using the plugin: the data are written in folders next to the project file.

More details are in [`beepic/README.md`](beepic/README.md) where available.

## The BeeGis plugins
[beeRock](https://github.com/Beegis/beeRock) · [beeDip](https://github.com/Beegis/beeDip) · [beePic](https://github.com/Beegis/beePic) · [beeBook](https://github.com/Beegis/beeBook) · [beeHand](https://github.com/Beegis/beeHand)

## How to cite
If you use beePic in your work, please cite the software archive on Zenodo and the BeeGis article (in preparation):

> De Donatis, M. (2026). *beePic* (version 2.0.1) [QGIS plugin]. Zenodo. https://doi.org/10.5281/zenodo.25480941

The DOI https://doi.org/10.5281/zenodo.25480940 always points to the latest version. Citation details are in [`CITATION.cff`](CITATION.cff); on GitHub use *Cite this repository*.

## Bug reports and ideas
Please open an [issue](https://github.com/Beegis/beePic/issues) or write to info@beegis.it.

## Licence
beePic is free software released under the GNU General Public License v3.0 or later (see [LICENSE](LICENSE)).

Conceived, developed and tested by Mauro De Donatis (Department of Pure and Applied Sciences (DiSPeA), University of Urbino Carlo Bo, Italy).
