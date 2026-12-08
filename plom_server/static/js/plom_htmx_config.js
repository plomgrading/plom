// @license magnet:?xt=urn:btih:0b31508aeb0634b347b8270c7bee4d411b5d4109&dn=agpl-3.0.txt AGPL-3.0
/*
    SPDX-License-Identifier: AGPL-3.0-or-later
    Copyright (C) 2026 Aidan Murphy
*/

/* global htmx */

// OOTB, response-targets changes event.detail.successful
// to true on error responses, which is surprising behavior,
// so we adopt a more sensible default.
// see "Configure" in the response-targets docs:
// https://htmx.org/extensions/response-targets/
htmx.config.responseTargetUnsetsError = false;
// @license-end
