"""4DMap — four-axis inspection coordinate frame (4DM-WP-1.0).

Not a truth engine. Not Lumen. Not GIS. Not a Node Gate.
Author: Aziel Eliab only.
"""

from .card import CardError, digest, make_card, verify_card
from .data_layers import (
    EPISTEMIC_LADDER,
    LAYER_CONTRACT_SPEC,
    build_layer_card,
    build_layer_gap,
    build_layer_span,
    evaluate_layers_at_epoch,
    list_phase1_catalog,
    phase1_fixture_cards,
    verify_layer_card,
)
from .ops import dispatch
from .scope import (
    AKM,
    AUTHOR,
    BUCKET,
    GUARDRAIL,
    LIMITATION,
    LIVE_OPS,
    MASTER33,
    PIPELINE,
    PRODUCT,
    PRODUCT_NAME,
    SPEC,
    ZION_CAP,
    __version__,
)
from .viewer import (
    VIEWER_ENGINES,
    VIEWER_MODES,
    detect_default_engine,
    resolve_viewer_engine,
    switch_viewer_state,
    viewer_config,
)

__all__ = [
    "AKM",
    "AUTHOR",
    "BUCKET",
    "CardError",
    "EPISTEMIC_LADDER",
    "GUARDRAIL",
    "LAYER_CONTRACT_SPEC",
    "LIMITATION",
    "LIVE_OPS",
    "MASTER33",
    "PIPELINE",
    "PRODUCT",
    "PRODUCT_NAME",
    "SPEC",
    "VIEWER_ENGINES",
    "VIEWER_MODES",
    "ZION_CAP",
    "__version__",
    "build_layer_card",
    "build_layer_gap",
    "build_layer_span",
    "detect_default_engine",
    "digest",
    "dispatch",
    "evaluate_layers_at_epoch",
    "list_phase1_catalog",
    "make_card",
    "phase1_fixture_cards",
    "resolve_viewer_engine",
    "switch_viewer_state",
    "verify_card",
    "verify_layer_card",
    "viewer_config",
]
