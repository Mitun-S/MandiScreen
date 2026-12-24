"""Azure Functions: once a day, copy the last good refresh (prices and pages) from GitHub to Blob Storage.

Deploy this file and host.json with this repository's server/ folder beside them, and httpx, azure-functions,
azure-storage-blob and azure-identity in requirements.txt. Settings: PAGES_URL (the release folder) and
MIRROR_TO=azure:https://<account>.blob.core.windows.net/<container>. The app's managed identity needs "Storage Blob Data Contributor".
"""
from __future__ import annotations

import logging
import os

import azure.functions as func

from server import cloud

app = func.FunctionApp()


@app.timer_trigger(schedule="0 30 17 * * *", arg_name="timer", run_on_startup=False)
def mirror(timer: func.TimerRequest) -> None:
    logging.info("mirror: %s", cloud.mirror(os.environ["PAGES_URL"], cloud.storage(os.environ["MIRROR_TO"])))
