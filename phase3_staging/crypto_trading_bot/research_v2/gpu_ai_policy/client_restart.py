"""Client-only state serialization; the exchange account keeps running."""
import copy
from dataclasses import asdict
from .protective_orders import ProtectiveOrder, Connectivity


def serialize_client(sim):
    return {
        'orders': [copy.deepcopy(asdict(o)) for o in sim.orders.values()],
        'client_known': copy.deepcopy(sim.client_known),
        'client_known_position_qty': sim.client_known_position_qty,
        'client_known_position_id': sim.client_known_position_id,
        'client_last_observation_at': getattr(sim, 'client_last_observation_at', sim.last_market_at),
        'exchange_last_processed_market_at': sim.last_market_at,
        'position_reconciliation_state': sim.position_reconciliation_state,
    }


def restore_client(sim, state):
    """Restore only client knowledge onto the continuing exchange simulator."""
    sim.orders = {r['order_id']: ProtectiveOrder(**copy.deepcopy(r)) for r in state['orders']}
    sim.client_known = copy.deepcopy(state['client_known'])
    sim.client_known_position_qty = state['client_known_position_qty']
    sim.client_known_position_id = state['client_known_position_id']
    sim.client_last_observation_at = state.get('client_last_observation_at', state.get('last_market_at'))
    sim.position_reconciliation_state = 'PENDING'
    sim.connectivity = Connectivity.DISCONNECTED
