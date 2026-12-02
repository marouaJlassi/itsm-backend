import { Injectable } from '@nestjs/common';
import { Registry, Counter, collectDefaultMetrics } from 'prom-client';
@Injectable()
export class MetricsService {
    readonly registry = new Registry();
    readonly httpRequests = new Counter({
        name: 'http_requests_total',
        help: 'Nombre total de requêtes HTTP',
        labelNames: ['method', 'route', 'status_code'],
        registers: [this.registry],
    });
    constructor() {
        collectDefaultMetrics({ register: this.registry });
    }
}