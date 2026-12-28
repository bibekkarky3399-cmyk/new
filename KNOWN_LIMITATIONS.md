# Known limitations

## Not tested against live services

These parts passed tests with local stand-ins only. They need your accounts or an open internet connection:

- AI providers, Google sign-in, YouTube upload, playlists and Analytics
- Brave, Wikipedia, Wikimedia Commons, Internet Archive, NASA and Pexels
- Edge, Piper and Windows voices
- NVIDIA video encoding and the graphics card readings

## Limits set by YouTube

- Videos uploaded through a Google project that has not passed YouTube's API audit stay private.
- Google ends the connection after seven days while the consent screen is in "Testing".
- YouTube offers no search-volume figures. "Demand" is Wikipedia readers and views of competing videos.
- Some metrics are missing for some videos and periods.

## Platforms and income

- The app cannot promise views, acceptance into a payment programme or income.
- It uploads to YouTube only. TikTok, Instagram, Facebook and X versions are exported as a kit, and you post them yourself.
- Views and earnings from those platforms are typed in by you.
- Except for YouTube, the built-in length and text limits come from secondary sources that partly disagree. Correct them under **Platforms > Platform rules**.
- A version uses scenes from its project in their original order. It has no separate narration, so check that it makes sense on its own.
- Making many similar videos can cost a channel its place in YouTube's Partner Program. Automatic starting is limited for that reason.

## AI

- Quotes are checked word for word against the stored source, but a model can still misread one.
- Fact-checks cover only the sources in the linked research report.
- Idea scores and the retention review are a model's opinion, not predictions.
- Lessons from fewer than five videos are labelled as questions to test.
- Cloud models without a known price are refused unless you allow them under **AI providers > Limits and models**. They are then counted, but not in dollars.

## Production

- One video track with cuts and fades. There is no multitrack editor or waveform view.
- Subtitle timing is estimated from text length, not taken from the audio.
- Thumbnails combine a frame or picture with text. There is no image generation.
- Subtitles are not uploaded to YouTube as a caption track. Burn them in, or upload the file yourself.

## Rights

Licence information comes from the archives and can be wrong. The app records your decision; it cannot give legal clearance.

## System

- One owner, one connected channel and one channel profile at a time.
- Automation, including the content plan, runs only while the app is open.
- Access from other computers needs `YTAI_OWNER_API_KEY`, `ALLOWED_HOSTS` and HTTPS that you set up yourself.
- The API has no version prefix, because the dashboard is its only client and ships with it.
