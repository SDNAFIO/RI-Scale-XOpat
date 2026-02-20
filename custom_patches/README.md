# Custom xOpat Patches

This directory contains custom patches for xOpat that are outside the xopat submodule.

## How it works

1. Place your custom patch files (`.js` files) in this directory
2. When you run `run_viewer.sh`, the script will automatically:
   - Copy all `.js` files from this directory to `xopat/src/external/`
   - The patches will be available to xOpat

## Current Patches

### osd_drawer_patch.js
This patch provides backward compatibility for OpenSeadragon 5.x with code that expects the older Drawer API. It fixes the "OpenSeadragon.Drawer is not a constructor" error when using the annotations plugin.

The patch:
- Adds the missing `OpenSeadragon.Drawer` constructor
- Patches viewer instances to provide `drawer.canvas` and `drawer.context` properties
- Maintains backward compatibility with plugins expecting the older API

## Version Control

Custom patches in this directory are tracked in your main repository, not in the xopat submodule. The `run_viewer.sh` script handles copying them to xopat automatically.

## Adding New Patches

1. Create your patch file with a descriptive name (e.g., `my_custom_patch.js`)
2. Place it in this directory
3. If the patch needs to be loaded in a specific order, you may need to update the `xopat_env.json` file to include it in the correct position in the loading sequence 