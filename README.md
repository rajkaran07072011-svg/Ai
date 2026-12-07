# AI Video Agent

आइडिया दीजिए, एजेंट सीन लिखेगा, Veo से क्लिप बनवाएगा और ffmpeg से एडिट करके final_video.mp4 देगा।

## सेटअप (एक बार)
1. Python 3.10+ और ffmpeg इंस्टॉल करें।
2. `pip install -r requirements.txt`
3. https://aistudio.google.com से Gemini API key लें।
   (Veo वीडियो के लिए अकाउंट में बिलिंग चालू होना ज़रूरी हो सकता है।)
4. Key सेट करें:
   - Mac/Linux: `export GEMINI_API_KEY="आपकी_key"`
   - Windows: `set GEMINI_API_KEY=आपकी_key`

## चलाएँ
```
python video_agent.py "बारिश में चाय पीता एक बूढ़ा आदमी" --scenes 3 --title "चाय और बारिश" --music music.mp3
```

फाइनल वीडियो `output/final_video.mp4` में मिलेगा।

## ध्यान दें
- Meta AI का कोई सार्वजनिक वीडियो API नहीं है, इसलिए एजेंट Veo (Gemini) इस्तेमाल करता है।
  Meta से बनी क्लिप्स को `output/` में रखकर `edit()` से जोड़ा जा सकता है।
- मॉडल का नाम बदलना हो तो: `export VIDEO_MODEL="नया-मॉडल-नाम"`
- हर क्लिप बनने में कुछ मिनट लग सकते हैं और API का खर्च लगता है।
