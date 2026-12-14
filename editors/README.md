# Editor support for A

## Vim / Neovim
```sh
mkdir -p ~/.vim && cp -r editors/vim/* ~/.vim/          # Neovim: ~/.config/nvim/
```
Add to `~/.vimrc`:
```vim
syntax on
colorscheme a-dark        " optional dark theme made for A
```
Files ending in `.a` are detected automatically (syntax, `//` comments, 4-space indent).
The theme needs a true-colour terminal (`set termguicolors` is included).

## nano
```sh
mkdir -p ~/.nanorc.d && cp editors/nano/a.nanorc ~/.nanorc.d/
echo 'include "~/.nanorc.d/a.nanorc"' >> ~/.nanorc
```
nano themes are part of the syntax file: it uses the 16 terminal colours, so it follows your terminal palette.

## Acode (Android)
Plugin for the [Acode](https://github.com/Acode-Foundation/Acode) editor: highlighting, comment
toggling, bracket closing and auto-indent for `.a` and `.am` files. Works with current
CodeMirror based Acode and falls back to an Ace mode on older builds.
```sh
cd editors/acode && ./pack.sh     # -> dist/acode-a-language-1-release.zip
```
Copy the zip to the phone and install it from Acode: Settings → Plugins → ＋.
Tests: `npm install && npm test` (tokenizes every `.a`/`.am` file in the repo).
