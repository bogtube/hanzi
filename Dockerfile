FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir edge-tts pillow
# CC-CEDICT (freies Chinesisch-Englisch-Wörterbuch, CC BY-SA) für automatisches Pinyin
ADD https://www.mdbg.net/chinese/export/cedict/cedict_1_0_ts_utf-8_mdbg.txt.gz /opt/cedict.txt.gz
# Tatoeba-Sätze Chinesisch-Deutsch (CC BY 2.0 FR, tatoeba.org)
ADD https://downloads.tatoeba.org/exports/per_language/cmn/cmn_sentences.tsv.bz2 /opt/tatoeba/
ADD https://downloads.tatoeba.org/exports/per_language/deu/deu_sentences.tsv.bz2 /opt/tatoeba/
ADD https://downloads.tatoeba.org/exports/per_language/cmn/cmn-deu_links.tsv.bz2 /opt/tatoeba/
# makemeahanzi: Zerlegung der Zeichen (für ähnlich aussehende Ablenker)
ADD https://raw.githubusercontent.com/skishore/makemeahanzi/master/dictionary.txt /opt/makemeahanzi.txt
# Hanzi Writer (MIT) + Strichdaten (Arphic Public License), lokal ausgeliefert
ADD https://registry.npmjs.org/hanzi-writer/-/hanzi-writer-3.7.2.tgz /tmp/hw.tgz
ADD https://registry.npmjs.org/hanzi-writer-data/-/hanzi-writer-data-2.0.1.tgz /tmp/hwd.tgz
RUN mkdir -p /opt/hw/data \
 && tar -xzf /tmp/hw.tgz -C /tmp && cp /tmp/package/dist/hanzi-writer.min.js /opt/hw/ && rm -rf /tmp/package \
 && tar -xzf /tmp/hwd.tgz -C /tmp && cp /tmp/package/*.json /opt/hw/data/ && rm -rf /tmp/package /tmp/*.tgz \
 && rm -f /opt/hw/data/package.json && chmod -R a+rX /opt
WORKDIR /app
CMD ["python", "-u", "/app/app.py"]
