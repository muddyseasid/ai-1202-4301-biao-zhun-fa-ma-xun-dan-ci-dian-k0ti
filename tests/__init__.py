from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))

from massmatch.desk import Desk, principal
from massmatch.domain import sample_document


class Workspace(TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name)/'desk.sqlite3'
        self.desk = Desk(self.path)
        self.case = sample_document()
        self.at = self.case['at']
        self.reader = principal('reader','testing-desk')
        self.operator = principal('operator','testing-owner')

    def install_catalog(self):
        self.desk.stage(self.case['feed'])
        return self.desk.release({'batch':self.case['feed']['batch'],'expected':0,'aliases':self.case['aliases'],'at':self.at})

    def install_observations(self):
        return [self.desk.update(note) for note in self.case['before']]

    def weight_row(self, key, *, label, tag, nominal_mg=10000, grade='F1', material='inox',
                   bias_mg=0.08, uncertainty_mg=0.04, revision=1, audience=('reader', 'reviewer')):
        template = deepcopy(self.case['feed']['rows'][0])
        template.update({'key': key, 'label': label, 'group': key, 'revision': revision,
                         'audience': list(audience), 'tags': [tag]})
        template['fields'].update({'nominal_mg': nominal_mg, 'grade': grade, 'material': material,
                                   'bias_mg': bias_mg, 'uncertainty_mg': uncertainty_mg})
        return template

    def publish_rows(self, rows, *, expected, batch, aliases=None):
        staged = self.desk.stage({'batch': batch, 'rows': rows})
        return self.desk.release({'batch': staged['batch'], 'expected': expected,
                                  'aliases': self.case['aliases'] if aliases is None else aliases,
                                  'at': self.at})
