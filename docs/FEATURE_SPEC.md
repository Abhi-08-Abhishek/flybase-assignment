# Feature spec

**Value:** a property owner learns what happened on a patrol, and what needs action, without watching the video.

1. **Log what the drone sees.** Accept a patrol video, or typed scene descriptions, with a zone and time. Altitude, battery and GPS are optional and never guessed. Write one clear line per analysed frame. Show "unavailable" when the AI could not analyse a frame.
2. **Alert on what matters.** Fixed rules raise alerts for emergencies, night intruders, loitering, returning vehicles and drone safety. Each alert has a time, a place, a suggested action and a link to its frame.
3. **Find the evidence.** Search frames by object, zone or clock time, and ask questions in plain language. Every answer links to frames.

**Not included:** drone control, face or plate recognition, user accounts.

**Assumptions:** one patrol per mission; one frame a second is enough for a security patrol; the property has six named zones; the user gives the telemetry, because no drone is connected.
