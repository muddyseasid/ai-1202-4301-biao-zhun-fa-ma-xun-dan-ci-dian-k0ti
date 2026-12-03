from .contracts import LiveEvent
from .fold import fold
from ..primitives import Problem, decode, integer, key, moment, real, stable


def validate(event):
    data = event.values
    kind = event.kind
    if kind == 'exposure':
        key(data.get('receipt'), 'receipt')
        key(data.get('arm'), 'arm')
        real(data.get('propensity'), 'propensity', 0.01, 1)
    elif kind == 'outcome':
        key(data.get('receipt'), 'receipt')
        if type(data.get('success')) is not bool:
            raise Problem('BOOLEAN_REQUIRED', 'success')
    elif kind == 'reservation':
        left = integer(data.get('opens'), 'opens')
        right = integer(data.get('closes'), 'closes')
        if right <= left:
            raise Problem('EMPTY_RESERVATION')
        key(data.get('request'), 'request')
    elif kind == 'reading':
        key(data.get('schema'), 'schema')
    return event


def insert_reports(database, event):
    statement = '''INSERT INTO service_events(event_id,target,event_type,revision,observed_at,report)
                   VALUES (?, ?, ?, ?, ?, ?) RETURNING sequence'''
    return database.execute(statement,(event.event,event.target,event.kind,event.revision,event.at,stable(event.values))).fetchone()[0]


def write(connection, document, edition):
    event = validate(LiveEvent.parse(document))
    marker = event.event
    receipt = connection.execute('SELECT * FROM service_events WHERE event_id=?',(marker,)).fetchone()
    if receipt is not None:
        same_revision = receipt['target']==event.target and receipt['revision']==event.revision
        same_time = receipt['observed_at']==event.at and receipt['event_type']==event.kind
        if not (same_revision and same_time and stable(event.values)==receipt['report']):
            raise Problem('EVENT_ID_CONFLICT','event',409)
        return dict(event=marker,sequence=receipt['sequence'],replayed=True)
    revision = edition.rows.get(event.target)
    if not revision:
        raise Problem('EVENT_TARGET_MISSING','target',404)
    if revision['revision'] != event.revision:
        raise Problem('STALE_EVENT_REVISION','revision',409)
    verify_transition(connection,event,revision)
    return dict(event=marker,sequence=insert_reports(connection,event),replayed=False)


def snapshot(connection, edition, at):
    return fold(connection, edition, at, max(at,moment()))




def verify_transition(connection, event, listing):
    """Apply certificate hold checks before appending an observation."""
    if event.kind == 'resume':
        cutoff = connection.execute("""SELECT MAX(observed_at) FROM service_events
            WHERE target=? AND event_type IN ('block','resume')""",(event.target,)).fetchone()[0]
        if cutoff is not None and event.at <= cutoff:
            raise Problem('STALE_RESUME','at',409)

    if event.kind == 'access':
        granted = set(event.values['roles'])
        known = set(listing['audience'])
        if 'all' not in known and (granted - known):
            raise Problem('EVENT_CANNOT_EXPAND_PUBLISHED_SCOPE','roles',409)
    if event.kind in ('block','access'):
        most_recent = connection.execute("""SELECT observed_at FROM service_events
           WHERE target=? AND event_type=? ORDER BY observed_at DESC,sequence DESC LIMIT 1""",
           (event.target,event.kind)).fetchone()
        if most_recent is not None and most_recent['observed_at'] > event.at:
            raise Problem('STALE_' + ('ACCESS_CHANGE' if event.kind=='access' else 'SERVICE_STOP'),'at',409)
