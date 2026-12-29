# Known issues and limits

No open bug is known that loses data or uploads without approval.

## Not tested against live services

These parts passed tests with local stand-ins only. They need your accounts or an open internet connection:

- AI providers, Google sign-in, YouTube upload, playlists and Analytics
- Brave, Wikipedia, Wikimedia Commons, Internet Archive, NASA and Pexels
- Edge, Piper and Windows voices, ElevenLabs and OpenAI-compatible speech
- ComfyUI, Stable Diffusion WebUI and OpenAI-compatible images
- YouTube's official policy pages (the check runs on your computer)
- 3D rendering on a graphics card. It was tested with real Blender on a processor
- NVIDIA video encoding and the graphics card readings

## Limits set by YouTube

- Videos uploaded through a Google project that has not passed YouTube's API audit stay private.
- Google ends the connection after seven days while the consent screen is in "Testing".
- YouTube offers no search-volume figures. "Demand" is Wikipedia readers and views of competing videos.
- Some metrics are missing for some videos and periods. Returning viewers are not collected.
- The exact qualified watch hours are only on the Earn page in YouTube Studio.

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

- The editor has one track of main scenes, plus overlays, sound effects, narration and music. You set times as numbers. Blocks cannot be dragged, and there is no waveform.
- The draft preview is a small rendered file, not live playback.
- Subtitle timing is measured for narration recorded in the Voice studio. For other audio it is estimated.
- 3D scenes use simple objects, text, lights, materials and a camera. There are no imported models or rigged 3D characters. 3D has no instant preview.
- 2D characters are simple drawn figures. There is no lip-sync.
- Delivery and emotion settings depend on the voice service. Edge voices offer speed, pitch and volume only.
- Generative image editing (changing part of a picture with a prompt) depends on the picture service.
- Readability measurements of thumbnails cannot predict a click-through rate.

## Rights

Licence information comes from the archives and can be wrong. The app records your decision; it cannot give legal clearance.

## System

- One owner. There are no separate user accounts or roles.
- Several channels can be connected, but one is active at a time, and there is one channel profile.
- There is no demo mode with invented data. The two sample projects are real renders of clearly labelled test media.
- Free-tier allowances of outside services are not tracked. Use and cost are.
- Automation, including the content plan, runs only while the app is open.
- Access from other computers needs `YTAI_OWNER_API_KEY`, `ALLOWED_HOSTS` and HTTPS that you set up yourself.
- The API has no version prefix, because the dashboard is its only client and ships with it.
