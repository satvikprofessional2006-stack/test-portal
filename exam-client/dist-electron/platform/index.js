"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __exportStar = (this && this.__exportStar) || function(m, exports) {
    for (var p in m) if (p !== "default" && !Object.prototype.hasOwnProperty.call(exports, p)) __createBinding(exports, m, p);
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.getPlatformLockdownProvider = getPlatformLockdownProvider;
const macLockdown_1 = require("./macos/macLockdown");
const winLockdown_1 = require("./windows/winLockdown");
const fallbackLockdown_1 = require("./linux/fallbackLockdown");
let cachedProvider = null;
function getPlatformLockdownProvider() {
    if (cachedProvider)
        return cachedProvider;
    if (process.platform === 'darwin') {
        cachedProvider = new macLockdown_1.MacLockdownProvider();
    }
    else if (process.platform === 'win32') {
        cachedProvider = new winLockdown_1.WindowsLockdownProvider();
    }
    else {
        cachedProvider = new fallbackLockdown_1.FallbackLockdownProvider();
    }
    return cachedProvider;
}
__exportStar(require("./types"), exports);
