from .bind import router as bind_router
from .prime import router as prime_router
from .announcement import router as announcement_router
from .admin_menu import router as admin_menu_router
from .start import router as start_router
from .help import router as help_router
from .menu import router as menu_router
from .settings import router as settings_router
from .admin_buttons import router as admin_buttons_router
from .admin_input import router as admin_input_router
from .dcp import router as dcp_router
from .skills import router as skills_router
from .sets import router as sets_router
from .auctions import router as auctions_router
from .commands import router as commands_router
from .targets import router as targets_router
from .experience import router as experience_router


routers = [
    start_router,
    help_router,
    menu_router,
    settings_router,

    bind_router,
    prime_router,
    announcement_router,
    dcp_router,
    skills_router,
    sets_router,
    auctions_router,
    targets_router,
    commands_router,
    experience_router,

    admin_menu_router,
    admin_buttons_router,
    admin_input_router,
]