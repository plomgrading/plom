// @license https://creativecommons.org/licenses/by/3.0/ CC-BY-3.0
/*
    SPDX-License-Identifier: CC-BY-3.0
    Copyright (C) 2011-2024 The Bootstrap Authors
    Modified for Plom from the color mode toggler for Bootstrap's docs
    (https://getbootstrap.com/)
*/
function setTheme() {
  document.documentElement.setAttribute('data-bs-theme',
    (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'),
  );
}
setTheme();
window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', setTheme);
// @license-end
