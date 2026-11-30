__import__('os').environ['TZ'] = 'UTC'
import os
import time
if hasattr(time, 'tzset'):
    time.tzset()

import logging
from app import utils

utils.ensure_data_dir()
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(utils.log_path),
        logging.StreamHandler()
    ]
)
_logger = logging.getLogger(__name__)


def main():
    # a release can change requirements.txt: install the libraries it needs before importing them
    from app import bootstrap
    try:
        bootstrap.ensure_requirements()
    except Exception:
        _logger.exception('Cannot install the libraries of requirements.txt')

    from app import ui, web_api
    main_ui = ui.ViinSignUI()
    web_api.server_service.start_api_service()
    main_ui.start_ui(on_close=web_api.server_service.stop_api_service)


if __name__ == '__main__':
    _logger.info('---------Start Application----------')
    main()
