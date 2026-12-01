#!/bin/sh
# No crates: link the installed PortAudio library; tests do not open a device.
set -eu
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
LIB=$(pkg-config --variable=libdir portaudio-2.0)
rustc -O "$DIR/duplex.rs" -L "native=$LIB" -l portaudio -o "$DIR/duplex-native"
rustc --test "$DIR/duplex.rs" -L "native=$LIB" -l portaudio -o "$DIR/duplex-native-tests"
"$DIR/duplex-native-tests"
