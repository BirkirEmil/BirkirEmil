#!/bin/bash

echo "Updating system..."
sudo pacman -Syu
echo "System update completed."
read -n 1 -s -r -p "Press any key to close..."