# -*- coding: utf-8 -*-
from odoo import _, api, fields, models

# Internal meetings without the patient do not count as «last session».
NOT_PATIENT_SESSION_TYPES = ('coordinacion',)


class ResidentPsychologyExtend(models.Model):
    _inherit = 'cs.resident'

    therapist_user_id = fields.Many2one(
        'res.users',
        string='Terapeuta de referencia',
        tracking=True,
        domain=[('share', '=', False)],
        help='Recibe una actividad cada vez que se registra una llamada o contacto de la familia. '
             'Si se deja vacío, el aviso va a los usuarios del grupo «PIAI - Psicología».',
    )

    family_call_ids = fields.One2many(
        'cs.family.call',
        'resident_id',
        string='Llamadas / contactos familiares',
    )

    psychology_session_ids = fields.One2many(
        'cs.psychology.session', 'resident_id', string='Sesiones de psicología',
    )
    last_psychology_session_date = fields.Datetime(
        string='Última sesión de psicología',
        compute='_compute_last_psychology_session_date',
        store=True,
        index=True,
        help='Fecha de la última sesión de psicología realizada. No cuentan las llamadas a la '
             'familia, las consultas médicas ni las sesiones de coordinación.',
    )

    psychology_session_count = fields.Integer(
        compute='_compute_psychology_session_count',
        string='Sesiones Psicología',
    )

    @api.depends(
        'psychology_session_ids.session_date',
        'psychology_session_ids.state',
        'psychology_session_ids.session_type',
    )
    def _compute_last_psychology_session_date(self):
        for rec in self:
            dates = rec.psychology_session_ids.filtered(
                lambda s: s.state == 'done' and s.session_type not in NOT_PATIENT_SESSION_TYPES
            ).mapped('session_date')
            rec.last_psychology_session_date = max(dates) if dates else False

    @api.depends_context('uid')
    def _compute_psychology_session_count(self):
        # Sin permiso de lectura sobre psicología (p. ej. Administración) el contador es 0.
        if not self.env['cs.psychology.session'].has_access('read'):
            for rec in self:
                rec.psychology_session_count = 0
            return
        groups = self.env['cs.psychology.session']._read_group(
            domain=[('resident_id', 'in', self.ids)],
            groupby=['resident_id'],
            aggregates=['__count'],
        )
        counts = {resident.id: count for resident, count in groups}
        for rec in self:
            rec.psychology_session_count = counts.get(rec.id, 0)

    def action_open_psychology_sessions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Sesiones de Psicología — %s') % self.name,
            'res_model': 'cs.psychology.session',
            'view_mode': 'list,form',
            'domain': [('resident_id', '=', self.id)],
            'context': {'default_resident_id': self.id},
        }
