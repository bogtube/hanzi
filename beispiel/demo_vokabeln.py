#!/usr/bin/env python3
"""Legt ein paar Anfänger-Vokabeln an, damit die App nicht leer ist.
Aufruf: python3 beispiel/demo_vokabeln.py [http://localhost:8095]"""
import json, sys, urllib.request

BASIS = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8095").rstrip("/")
WOERTER = [
    ("你好", "nǐ hǎo", "hallo"), ("谢谢", "xièxie", "danke"), ("老师", "lǎoshī", "Lehrer(in)"),
    ("学生", "xuésheng", "Schüler, Student"), ("朋友", "péngyou", "Freund(in)"), ("中国", "Zhōngguó", "China"),
    ("德国", "Déguó", "Deutschland"), ("喝茶", "hē chá", "Tee trinken"), ("吃饭", "chī fàn", "essen"),
    ("学习", "xuéxí", "lernen"), ("汉字", "hànzì", "chinesisches Schriftzeichen"), ("电脑", "diànnǎo", "Computer"),
    ("今天", "jīntiān", "heute"), ("明天", "míngtiān", "morgen"), ("喜欢", "xǐhuan", "mögen"),
]
for hanzi, pinyin, de in WOERTER:
    req = urllib.request.Request(BASIS + "/api/vokabeln", method="POST",
                                 data=json.dumps({"hanzi": hanzi, "pinyin": pinyin, "de": de}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10)
        print("angelegt:", hanzi)
    except urllib.error.HTTPError as e:
        print(hanzi, e.code, e.read().decode()[:80])
