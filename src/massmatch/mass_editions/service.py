from .contracts import Edition, alias_entries
from .reconcile import apply_changes, recover_rows, summarize_change
from ..primitives import Problem, decode, fingerprint, integer, stable


def head(connection, sequence=None):
    if sequence is None:
        sql = 'SELECT e.* FROM serving_head h LEFT JOIN serving_editions e ON e.sequence=h.active WHERE h.singleton=1'
        row = connection.execute(sql).fetchone()
        if row['sequence'] is None:
            return Edition()
    elif sequence == 0:
        return Edition()
    else:
        row = connection.execute('SELECT * FROM serving_editions WHERE sequence=?',(sequence,)).fetchone()
        if not row:
            raise Problem('NO_SUCH_EDITION','edition',404)
    attributes = decode(row['payload'])
    return Edition(row['sequence'],row['stamp'],row['written_at'],**attributes)


def must_follow(sql, token):
    current = head(sql)
    if integer(token,'expected') != current.number:
        raise Problem('EDITION_ADVANCED','expected',409)
    return current


def activate(sql, predecessor, state, reason, now):
    signature = fingerprint(state)
    step = predecessor.number+1
    data = stable(state)
    pointer = sql.execute('UPDATE serving_head SET active=? WHERE singleton=1 AND active=?',(step,predecessor.number))
    if pointer.rowcount != 1:
        raise Problem('EDITION_ADVANCED','expected',409)
    sql.execute('INSERT INTO serving_editions(sequence,parent,stamp,payload,source,written_at) VALUES (?,?,?,?,?,?)',
                (step,predecessor.number,signature,data,reason,now))
    return dict(edition=step,parent=predecessor.number,stamp=signature,records=len(state['rows']))


def release(connection, expected, incoming, aliases, source, at):
    latest = must_follow(connection,expected)
    change = apply_changes(latest,incoming)
    terms = alias_entries(aliases) if aliases is not None else latest.aliases
    data = dict(zip(('rows','tombstones','scoped'),change[:3],strict=True),aliases=terms)
    if fingerprint(data)==latest.stamp:
        raise Problem('EMPTY_EDITION',status=409)
    return activate(connection,latest,data,source,at)|{'changed':change[3],'unchanged':change[4],
                                                'impact':summarize_change(latest.rows,data['rows'])}


def restore(connection, expected, target, at):
    active = must_follow(connection,expected)
    wanted = integer(target,'target',1)
    previous = head(connection,wanted)
    if wanted >= active.number:
        raise Problem('TARGET_MUST_BE_OLDER','target',409)
    rows, erased, licenses = recover_rows(active,previous)
    checked = {'rows':rows,'tombstones':erased,'scoped':licenses,'aliases':previous.aliases}
    return activate(connection,active,checked,'restore:'+str(wanted),at)|{
        'restored_from':wanted,'suppressed':list(sorted(previous.rows.keys()-rows.keys())),
        'impact':summarize_change(active.rows,rows)}


def history(connection, cap):
    fields = ('sequence','parent','stamp','source','written_at')
    columns = ','.join(fields)
    return [dict(zip(fields,entry,strict=True)) for entry in connection.execute(
        f'SELECT {columns} FROM serving_editions ORDER BY sequence DESC LIMIT ?', (cap,))]
