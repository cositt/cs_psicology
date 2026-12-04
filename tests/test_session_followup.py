from datetime import datetime

from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'cs_psychology')
class TestSessionFollowup(TransactionCase):
    """Ronda Salud (Nacho, 3-12-2026): fixed session sections, last psychology session per
    resident, and a calendar that follows the psychologist without inviting the patient."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.resident = cls._resident('Residente Última Sesión', '88888801A')
        cls.other = cls._resident('Residente Sin Sesiones', '88888802B')

    @classmethod
    def _resident(cls, name, dni):
        return cls.env['cs.resident'].create({
            'name': name, 'dni': dni, 'fecha_nacimiento': '1980-01-01',
        })

    def _session(self, resident=None, when=datetime(2026, 11, 10, 10, 0), state='done', **vals):
        return self.env['cs.psychology.session'].create({
            'resident_id': (resident or self.resident).id,
            'session_date': when,
            'state': state,
            **vals,
        })

    # ── Fixed sections ────────────────────────────────────────────────────────
    def test_session_has_the_fixed_sections(self):
        session = self._session(
            session_how='Receptivo', session_redirect='Se cambió de tema',
            session_problems='Insomnio', session_evolution='advances',
            session_to_work='Rutina de sueño',
        )
        self.assertEqual(session.session_evolution, 'advances')
        values = dict(self.env['cs.psychology.session']._fields['session_evolution'].selection)
        self.assertEqual(set(values), {'advances', 'stays', 'no_advance'})
        self.assertEqual(values['advances'], 'Avanza')
        self.assertEqual(values['stays'], 'Se mantiene')
        self.assertEqual(values['no_advance'], 'No avanza')

    def test_form_shows_the_sections(self):
        arch = self.env['cs.psychology.session'].get_view(view_type='form')['arch']
        for name in ('session_how', 'session_redirect', 'session_problems',
                     'session_evolution', 'session_to_work'):
            self.assertIn(name, arch)

    # ── Last psychology session ───────────────────────────────────────────────
    def test_no_session_means_no_date(self):
        self.assertFalse(self.other.last_psychology_session_date)

    def test_only_done_sessions_count(self):
        self._session(when=datetime(2026, 11, 20, 9, 0), state='planned')
        self._session(when=datetime(2026, 11, 21, 9, 0), state='cancelled')
        self.assertFalse(self.resident.last_psychology_session_date)
        self._session(when=datetime(2026, 11, 10, 10, 0), state='done')
        self.assertEqual(self.resident.last_psychology_session_date, datetime(2026, 11, 10, 10, 0))

    def test_takes_the_most_recent_done_session(self):
        self._session(when=datetime(2026, 10, 1, 9, 0))
        self._session(when=datetime(2026, 11, 15, 9, 0))
        self._session(when=datetime(2026, 9, 1, 9, 0))
        self.assertEqual(self.resident.last_psychology_session_date, datetime(2026, 11, 15, 9, 0))

    def test_coordination_sessions_do_not_count(self):
        self._session(when=datetime(2026, 10, 1, 9, 0), session_type='individual')
        self._session(when=datetime(2026, 11, 30, 9, 0), session_type='coordinacion')
        self.assertEqual(self.resident.last_psychology_session_date, datetime(2026, 10, 1, 9, 0))

    def test_family_calls_do_not_count(self):
        self.env['cs.family.call'].create({
            'resident_id': self.resident.id, 'contacted_name': 'Hermana', 'notes': 'Llamada',
        })
        self.assertFalse(self.resident.last_psychology_session_date)

    def test_date_follows_the_state_of_the_session(self):
        session = self._session(state='planned', when=datetime(2026, 11, 5, 9, 0))
        self.assertFalse(self.resident.last_psychology_session_date)
        session.action_mark_done()
        self.assertEqual(self.resident.last_psychology_session_date, datetime(2026, 11, 5, 9, 0))
        session.action_mark_cancelled()
        self.assertFalse(self.resident.last_psychology_session_date)

    def test_list_puts_never_seen_first_then_oldest_session_first(self):
        recent = self._resident('Residente Reciente', '88888803C')
        old = self._resident('Residente Antiguo', '88888804D')
        self._session(recent, when=datetime(2026, 11, 28, 9, 0))
        self._session(old, when=datetime(2026, 8, 1, 9, 0))
        ordered = self.env['cs.resident'].search(
            [('id', 'in', (recent | old | self.other).ids)],
            order='last_psychology_session_date asc nulls first, id')
        self.assertEqual(ordered.ids, [self.other.id, old.id, recent.id])

    def test_resident_list_action_is_ordered_that_way(self):
        action = self.env.ref('cs_psicology.action_resident_last_psychology_session')
        self.assertEqual(action.res_model, 'cs.resident')
        arch = self.env['cs.resident'].get_view(
            self.env.ref('cs_psicology.view_resident_last_psychology_session_list').id,
            view_type='list')['arch']
        self.assertIn('nulls first', arch)
        self.assertIn('last_psychology_session_date', arch)

    # ── Calendar ──────────────────────────────────────────────────────────────
    def _psychologist(self, with_user=True):
        user = new_test_user(self.env, login='psico_agenda', name='Psicóloga Agenda') if with_user else False
        worker = self.env['cs.worker'].create({
            'partner_id': self.env['res.partner'].create({'name': 'Psicóloga Agenda Contacto'}).id,
            'job_title': 'psicólogo',
            'user_id': user.id if user else False,
        })
        return worker, user

    def test_event_is_organised_by_the_worker_user(self):
        worker, user = self._psychologist()
        session = self._session(psychologist_id=worker.id, state='planned')
        self.assertEqual(session.calendar_event_id.user_id, user)

    def test_event_falls_back_to_the_registering_user_without_link(self):
        worker, _user = self._psychologist(with_user=False)
        session = self._session(psychologist_id=worker.id, state='planned')
        self.assertEqual(session.calendar_event_id.user_id, self.env.user)

    def test_patient_never_gets_an_invitation_email(self):
        self.resident.partner_id.email = 'paciente.prueba@example.com'
        mails_before = self.env['mail.mail'].search_count([])
        session = self._session(state='planned')
        self.assertIn(self.resident.partner_id, session.calendar_event_id.partner_ids)
        session.write({'session_date': datetime(2026, 12, 20, 9, 0)})
        mails = self.env['mail.mail'].search([
            ('id', '>', 0), ('recipient_ids', 'in', self.resident.partner_id.id),
        ])
        self.assertFalse(mails)
        self.assertEqual(self.env['mail.mail'].search_count([]), mails_before)
