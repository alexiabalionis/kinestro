PREFIX := $(shell brew --prefix)
FREENECT = -I$(PREFIX)/include -L$(PREFIX)/lib -lfreenect -lpthread
PYTHON ?= python3
MODELS = https://storage.googleapis.com/mediapipe-models
FACE_SHA = 64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff
HAND_SHA = fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1

all: build/bridge build/mic

build/%: kinect/%.c
	@mkdir -p build
	cc -O2 -Wall $< $(FREENECT) -o $@

run: all
	$(PYTHON) kinestro/server.py

# Python packages for hand tracking (in ./venv) and Google's face and hand models
setup: all web/vendor/face_landmarker.task web/vendor/hand_landmarker.task
	$(PYTHON) -m venv venv
	venv/bin/python -m pip install -q -r requirements.txt

web/vendor/face_landmarker.task:
	curl -fL --progress-bar -o $@.part $(MODELS)/face_landmarker/face_landmarker/float16/1/face_landmarker.task
	echo "$(FACE_SHA)  $@.part" | shasum -a 256 -c - && mv $@.part $@

web/vendor/hand_landmarker.task:
	curl -fL --progress-bar -o $@.part $(MODELS)/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task
	echo "$(HAND_SHA)  $@.part" | shasum -a 256 -c - && mv $@.part $@

test:
	PYTHONPATH=kinestro $(PYTHON) -m unittest discover -v -s tests

.PHONY: all run setup test
