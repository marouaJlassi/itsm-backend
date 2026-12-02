import { Controller, Get, Res } from '@nestjs/common';
import type { Response } from 'express';
import { MetricsService } from './metrics.service.js';
import { Public } from '../auth/decorators/public.decorator.js';
import { SkipThrottle } from '@nestjs/throttler';

@Public()
@SkipThrottle()

@Controller('metrics')
export class MetricsController {
    constructor(private readonly metrics: MetricsService) { }
    @Get()
    async get(@Res() res: Response) {
        res.set('Content-Type', this.metrics.registry.contentType);
        res.send(await this.metrics.registry.metrics());
    }
}