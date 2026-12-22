# Texture bases for the film scene

`floor_concrete.jpg`, `cabinet_door_red.jpg` and `note_plate_base.jpg` were generated with an AI
image generator (Codex CLI image generation) from prompts that ask for blank, text-free surfaces.
All lettering in the film (the notice text, signs, captions) is drawn afterwards by
`scripts/make_textures_v7.py`, never by the generator. Used only for the Blender film render:
the simulation itself does not use them (the Go2 camera in MuJoCo sees its own flat-colour plate).
