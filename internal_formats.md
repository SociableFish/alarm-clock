# This application's internal formats:
## In `config.json`:
It must be:
* (For now) an object with no fields

## In `assets/dialogues`
### In `info.json`:
It must be:
* An array with at least one element, all must be:
    * 2 element arrays
        * `0`: String
        * `1`: An array with at least one element, all must be:
            * A 2 element array
                * `0`: String
                * `1`: String that is a dialogue path relative to `assets/dialogues`

A ***dialogue*** is a JSON file that must be:
* An array with at least one element, all must be:
    * Objects with only these fields:
        * `"face"`: (Optional) Name of valid face in `assets/faces`
        * `"face_fixed"`: (Optional, default `false`) Bool
            * Must be `false` if no face is provided
        * `"ribbon"`: (Optional, default `false`) Bool
            * Must be `false` if no face is provided or it does not define `"ribbon_pos"`
        * `"text"`: An array, all elements (if any) must be:
            * Objects with only these fields:
                * `"text"`: String
                * `"color"`: (Optional) String satisfying regex `#[0-9a-fA-F]{6}`
                * `"pos"`: (Optional) One of
                    * `"still"` (default)
                    * `"wave"`
                    * `"shake"`
                * `"wait"`: (Optional) Non-negative integer
        * `"align_asterisk_lines"`: (Optional, default `false`) Bool
        * `"of_mettaton"`: (Optional, default `false`) Bool
        * `"font"`: (Optional) One of
            * `"Determination Mono"` (default)
            * `"Undertale Sans"`
            * `"Undertale Papyrus"`
        * `"sounds"`: (Optional) Name of valid sound set in `assets/sounds`
        * `"phone_sound"`: : (Optional, default `false`) Bool

## In `assets/faces`
A ***face*** is a folder with only `info.json` and `n.png` for all `n` in `0..max`.

### In `<face name>/info.json`:
It must be:
* An object with only these fields:
    * `"x_pos"`: Integer
    * `"y_pos"`: Integer
    * `"of_toriel"`: (Optional, default `false`) Optional
    * `"ribbon_pos"`: (Optional) One of:
        * Array of 2 integers
        * Array of arrays of 2 integers
            * Length must match the number of images

## In `assets/sounds`
A ***sound set*** is a folder with at least one and only sound files in a `pygame-ce` supported format.