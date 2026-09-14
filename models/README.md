# YAMNet

Downloaded from Google's MediaPipe model distribution:
https://storage.googleapis.com/mediapipe-models/audio_classifier/yamnet/float32/1/yamnet.tflite

SHA256: 4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf

Class map: https://raw.githubusercontent.com/tensorflow/models/master/research/audioset/yamnet/yamnet_class_map.csv
SHA256: cdf24d193e196d9e95912a2667051ae203e92a2ba09449218ccb40ef787c6df2

Reference: https://ai.google.dev/edge/mediapipe/solutions/audio/audio_classifier
YAMNet code and class map: https://github.com/tensorflow/models/tree/master/research/audioset/yamnet (Apache-2.0).
This is an existing general audio classifier; it does not identify Nua or diagnose anxiety. Only Bark/Yip/Bow-wow and Howl are enabled by default. Whimper (dog) is optional and experimental.
