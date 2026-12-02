import { NestFactory } from '@nestjs/core';
import { ValidationPipe } from '@nestjs/common';
import { SwaggerModule, DocumentBuilder } from '@nestjs/swagger';
import { AppModule } from './app.module.js';
import { MetricsService } from './metrics/metrics.service.js';
import type { Request, Response, NextFunction } from 'express';
async function bootstrap() {
  const app = await NestFactory.create(AppModule);
  app.setGlobalPrefix('api', { exclude: ['health', 'metrics'] });
  app.enableCors({
    origin: process.env.CORS_ORIGIN?.split(',') ?? ['http://localhost:5173'],
    credentials: true,
  });
  app.useGlobalPipes(
    new ValidationPipe({ whitelist: true, transform: true, forbidNonWhitelisted: true }),
  );
  // Comptage des requêtes HTTP pour Prometheus
  const metrics = app.get(MetricsService);
  app.use((req: Request, res: Response, next: NextFunction) => {
    res.on('finish', () => {
      metrics.httpRequests.inc({
        method: req.method,
        route: req.route?.path ?? 'unmatched',
        status_code: res.statusCode,
      });
    });
    next();
  });
  const config = new DocumentBuilder()
    .setTitle('ITSM API')
    .setDescription('API de gestion des tickets IT')
    .setVersion('1.0')
    .addBearerAuth()
    .build();
  SwaggerModule.setup('api/docs', app, SwaggerModule.createDocument(app, config));
  await app.listen(process.env.PORT ?? 3003);
}
bootstrap();