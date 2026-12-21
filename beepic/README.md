# beePic – QGIS 3.40 plugin

Install: Plugins → Manage and Install Plugins → Install from ZIP → beepic.zip.

«beePic» toolbar (left to right):
1. Create new beePic layer – creates the `beepic` folder next to the .qgz with `beepic.gpkg` and the copies of all photos
2. Import georeferenced photos (EXIF) – symbol: eye + map
3. Synchronize photos by date/time (GPX) – symbol: eye + satellite. The .gpx can also be copied into the project's `GPX` folder and drawn in a GPX layer (new, or added to an existing one)
4. Add photo – click on the map; azimuth, dip, author, color; symbol: eye + 45° cone fading to transparent
5. Show photo – selected points, or click a point
6. Photo table (lasso) – clickable thumbnails, editable fields, «Create PDF photobook» button
7. Eraser – delete a photo point by clicking it

Notes: JPEG photos (.jpg/.jpeg) are read. Save the project before creating the layer.

Version 2.0.0: the whole interface, folders, field names and values are now in English.
Layers made with earlier versions (Italian field names such as `titolo`, `fonte`, `colore`) are renamed
automatically when the project is opened or a beePic tool is used; save the project afterwards.

Version 2.0.1: plugin information only (author e-mail, repository, tracker and homepage); no change to the code.
