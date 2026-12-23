import django.core.validators
import django.db.models.deletion
import django.utils.timezone
import django_lifecycle.mixins
import job_service.fields
import job_service.helpers
import model_utils.fields
import uuid
from django.db import migrations, models

class Migration(migrations.Migration):
    initial=True
    dependencies=[]
    operations=[
        migrations.CreateModel(
            name='Tenant',
            fields=[
                ('id',models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created',model_utils.fields.AutoCreatedField(default=django.utils.timezone.now, editable=False, verbose_name='created')),
                ('modified',model_utils.fields.AutoLastModifiedField(default=django.utils.timezone.now, editable=False, verbose_name='modified')),
                ('name',job_service.fields.SanitisedCharField(max_length=255, validators=[django.core.validators.ProhibitNullCharactersValidator(), job_service.fields.string_input_validator])),
                ('api_key',job_service.fields.SanitisedCharField(db_index=True, default=job_service.helpers.generate_api_key, max_length=128, unique=True, validators=[django.core.validators.ProhibitNullCharactersValidator(), job_service.fields.string_input_validator])),
                ('credits',models.IntegerField(default=0, validators=[django.core.validators.MinValueValidator(0)])),
            ],
            options={
                'ordering': ('id'),
                'constraints': [models.CheckConstraint(condition=models.Q(('credits__gte',0)),name='tenant_credits_non_negative')],
            },
            bases=(django_lifecycle.mixins.LifecycleModelMixin,models.Model)
        ),
        migrations.CreateModel(
            name='Job',
            fields=[
                ('created', model_utils.fields.AutoCreatedField(default=django.utils.timezone.now, editable=False, verbose_name='created')),
                ('modified', model_utils.fields.AutoLastModifiedField(default=django.utils.timezone.now, editable=False, verbose_name='modified')),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('idempotency_key', job_service.fields.SanitisedCharField(max_length=255, validators=[django.core.validators.ProhibitNullCharactersValidator(), job_service.fields.string_input_validator])),
                ('payload', models.JSONField(blank=True, default=dict)),
                ('payload_hash', models.CharField(blank=True, editable=False, max_length=64)),
                ('status', job_service.fields.SanitisedCharField(choices=[('PENDING', 'PENDING'), ('PROCESSING', 'PROCESSING'), ('COMPLETED', 'COMPLETED'), ('FAILED', 'FAILED')], db_index=True, default='PENDING', max_length=20, validators=[django.core.validators.ProhibitNullCharactersValidator(), job_service.fields.string_input_validator])),
                ('result', models.JSONField(blank=True, null=True)),
                ('error_message', models.TextField(blank=True, null=True)),
                ('credit_refunded', models.BooleanField(default=False)),
                ('attempts', models.PositiveIntegerField(default=0)),
                ('started_at', models.DateTimeField(blank=True, null=True)),
                ('completed_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(db_index=True, default=django.utils.timezone.now, editable=False)),
                ('tenant', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='jobs', related_query_name='job', to='jobs.tenant')),
            ],
            options={
                'ordering': ('-created_at',),
                'indexes': [models.Index(fields=['tenant', 'created_at'], name='jobs_job_tenant__0c89ef_idx'), models.Index(fields=['status', 'started_at'], name='jobs_job_status_dd8212_idx')],
                'constraints': [models.UniqueConstraint(fields=('tenant', 'idempotency_key'), name='unique_tenant_idempotency_key')],
            },
            bases=(django_lifecycle.mixins.LifecycleModelMixin, models.Model)
        )
    ]