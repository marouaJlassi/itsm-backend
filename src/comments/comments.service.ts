import { ForbiddenException, Injectable, NotFoundException } from '@nestjs/common';
import { PrismaService } from '../prisma/prisma.service.js';
import { TicketsService } from '../tickets/tickets.service.js';
import type { AuthUser } from '../auth/auth-user.interface.js';
import { CreateCommentDto } from './dto/create-comment.dto.js';

const authorSelect = { select: { id: true, name: true, role: true } };

@Injectable()
export class CommentsService {
  constructor(
    private readonly prisma: PrismaService,
    private readonly tickets: TicketsService,
  ) {}

  async findAll(ticketId: number, user: AuthUser) {
    await this.tickets.ensureVisible(ticketId, user);
    return this.prisma.comment.findMany({
      where: { ticketId },
      orderBy: { createdAt: 'asc' },
      include: { author: authorSelect },
    });
  }

  async create(ticketId: number, dto: CreateCommentDto, user: AuthUser) {
    await this.tickets.ensureVisible(ticketId, user);
    return this.prisma.comment.create({
      data: { content: dto.content, ticketId, authorId: user.id },
      include: { author: authorSelect },
    });
  }

  async remove(ticketId: number, id: number, user: AuthUser) {
    await this.tickets.ensureVisible(ticketId, user);

    const comment = await this.prisma.comment.findFirst({ where: { id, ticketId } });
    if (!comment) throw new NotFoundException(`Commentaire ${id} introuvable`);

    if (user.role !== 'ADMIN' && comment.authorId !== user.id) {
      throw new ForbiddenException('Vous ne pouvez supprimer que vos propres commentaires');
    }

    await this.prisma.comment.delete({ where: { id } });
    return { deleted: true };
  }
}