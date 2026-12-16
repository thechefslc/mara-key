#!/bin/bash
# Mara Key (EmulationStation system-selected): see /userdata/system/scripts/mara-key.sh
exec "${USERDATA:-/userdata}"/system/scripts/mara-key.sh system "$1"
