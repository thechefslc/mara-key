#!/bin/bash
# Mara Key (EmulationStation game-selected): see /userdata/system/scripts/mara-key.sh
exec "${USERDATA:-/userdata}"/system/scripts/mara-key.sh select "$1" "$2" "$3"
