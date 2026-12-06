# Icons
Only two drawn icons exist: `logo.svg` (brand mark) and `upload.svg` (dropzone). Both are also inlined in the template.
Status marks are plain text glyphs set in the UI font, not icons: `✓` ok · `!` caution · `×` error · `ƒ` calculated · `→` next · `=` match.
There are no raster images or font files; fonts load from Google Fonts (Geist, Geist Mono, Newsreader). To self-host, download those
three families and replace the `<link>` in index.html with @font-face rules.
