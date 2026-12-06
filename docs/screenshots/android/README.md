# Android screenshots (JVM-rendered)

These images are **not captures from a phone or an emulator**. They were rendered on the JVM by Robolectric 4.18.1, using
its native graphics mode (`@GraphicsMode(NATIVE)`, Android 15 / SDK 35 runtime). The test drew the real activities
(`MainActivity`, `ReaderActivity`) and saved them as PNG files. No emulator could run in the build environment (no
KVM). Robolectric renders platform Views with the real Android graphics code, but the images differ from a device:

- the system status bar and navigation bar are not drawn
- **WebView content is not rendered**, so `phone-reader-chrome.png` shows the reader's top bar, chapter title and
  bottom controls around an empty page, not the story text
- the dialog in `phone-reader-settings.png` is a separate window, which the test helper drew over a dimmed copy of the
  activity

All content is invented demo data written through the app's real library APIs (`DemoData.java`): story titles,
authors, the "Lighthouse Readers' Guild" group, generated cover art, reading progress and a sample queue. There is no
real Fimfiction content and no personal data. The queue in the downloader screenshots is a staged state: the archiver
worker is not running, and the progress line is sample data.

To regenerate (from `android/`):

```
gradle :app:testReleaseUnitTest --tests net.fag.reader.ScreenshotTest
```

| Device configuration (Robolectric qualifiers) | Pixels |
|---|---|
| phone: `w360dp-h640dp-xhdpi` | 720 × 1280 |
| large phone: `w411dp-h891dp-xhdpi` | 822 × 1782 |
| tablet: `w800dp-h1280dp-hdpi`, with side navigation rail and grid | 1200 × 1920 |
| landscape phone: `w640dp-h360dp-land-xhdpi`, with rail | 1280 × 720 |

| File | Screen |
|---|---|
| `phone-library.png`, `phone-library-dark.png` | Library: search, sort, filters, story cards with reading progress (Fimfiction Light / Fimfiction Dark) |
| `phone-story-details.png` | Story details: cover, chips, actions, description, tags |
| `phone-downloader-queue.png` | Download: link entry, queue card with progress and controls, index jobs |
| `phone-index-result.png` | Index result: Only new / Download all / Selected, an excluded story shown with its blacklist tag |
| `phone-groups.png`, `phone-group.png`, `phone-group-dark.png` | Groups overview; group page with banner, icon, founder, description, nested folder tree |
| `phone-folder.png` | Folder page: breadcrumb, description, subfolder, stories |
| `phone-authors.png`, `phone-author.png` | Authors overview; author page |
| `phone-reading.png` | Reading: Continue reading, Bookmarked, History |
| `phone-reader-chrome.png` | Reader controls (story text not rendered: WebView) |
| `phone-reader-settings.png` | Reader settings: text size, font, line spacing, margins, colours |
| `phone-export.png` | Export: scope and format |
| `phone-storage.png` | Storage usage and safe cache clearing |
| `phone-settings.png` | Settings: interface and reading text size, downloading, blacklist, browser |
| `phone-themes.png`, `phone-theme-editor.png` | Theme list (built-ins and a custom theme) and the theme editor |
| `large-phone-*.png` | Library, group, downloader queue on a large phone |
| `tablet-*.png` | Library grid, story details, group, downloader queue with the side rail |
| `landscape-*.png` | Library and Reading in landscape, with the rail |
