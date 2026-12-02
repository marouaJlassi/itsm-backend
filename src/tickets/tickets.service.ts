import {
  BadRequestException,
  ForbiddenException,
  Injectable,
  NotFoundException,
} from '@nestjs/common';
import { Prisma, TicketStatus } from '@prisma/client';
import { PrismaService } from '../prisma/prisma.service.js';
import type { AuthUser } from '../auth/auth-user.interface.js';
import { CreateTicketDto } from './dto/create-ticket.dto.js';
import { UpdateTicketDto } from './dto/update-ticket.dto.js';
import { QueryTicketsDto } from './dto/query-tickets.dto.js';

// Jamais de mot de passe dans les relations
const ticketInclude = {
  author: { select: { id: true, name: true } },
  assignee: { select: { id: true, name: true } },
  category: true,
  _count: { select: { comments: true } },
} satisfies Prisma.TicketInclude;

@Injectable()
export class TicketsService {
  constructor(private readonly prisma: PrismaService) {}

  /** Périmètre de visibilité selon le rôle */
  private scope(user: AuthUser): Prisma.TicketWhereInput {
    if (user.role === 'ADMIN') return {};
    if (user.role === 'TECHNICIAN') {
      return {
        OR: [{ assigneeId: user.id }, { assigneeId: null }, { authorId: user.id }],
      };
    }
    return { authorId: user.id };
  }

  async findAll(q: QueryTicketsDto, user: AuthUser) {
    const filters: Prisma.TicketWhereInput = {
      status: q.status,
      priority: q.priority,
      categoryId: q.categoryId,
      assigneeId: q.assigneeId,
    };
    if (q.search) {
      filters.OR = [
        { title: { contains: q.search, mode: 'insensitive' } },
        { description: { contains: q.search, mode: 'insensitive' } },
      ];
    }
    const where: Prisma.TicketWhereInput = { AND: [this.scope(user), filters] };

    const [data, total] = await this.prisma.$transaction([
      this.prisma.ticket.findMany({
        where,
        include: ticketInclude,
        orderBy: { createdAt: 'desc' },
        skip: (q.page - 1) * q.limit,
        take: q.limit,
      }),
      this.prisma.ticket.count({ where }),
    ]);

    return { data, total, page: q.page, limit: q.limit };
  }

  async findOne(id: number, user: AuthUser) {
    const ticket = await this.prisma.ticket.findFirst({
      where: { AND: [{ id }, this.scope(user)] },
      include: {
        ...ticketInclude,
        comments: {
          orderBy: { createdAt: 'asc' },
          include: { author: { select: { id: true, name: true } } },
        },
      },
    });
    if (!ticket) throw new NotFoundException(`Ticket ${id} introuvable`);
    return ticket;
  }

  async create(dto: CreateTicketDto, user: AuthUser) {
    try {
      return await this.prisma.ticket.create({
        data: { ...dto, authorId: user.id },
        include: ticketInclude,
      });
    } catch (e) {
      this.handleError(e, 'Catégorie inexistante');
    }
  }

  async update(id: number, dto: UpdateTicketDto, user: AuthUser) {
    const ticket = await this.prisma.ticket.findFirst({
      where: { AND: [{ id }, this.scope(user)] },
    });
    if (!ticket) throw new NotFoundException(`Ticket ${id} introuvable`);

    const touchesStaffFields =
      dto.status !== undefined || dto.priority !== undefined || dto.assigneeId !== undefined;
    if (user.role === 'USER' && touchesStaffFields) {
      throw new ForbiddenException(
        'Seuls les techniciens et administrateurs modifient le statut, la priorité ou l’assignation',
      );
    }

    if (dto.assigneeId) {
      const assignee = await this.prisma.user.findUnique({ where: { id: dto.assigneeId } });
      if (!assignee || assignee.role === 'USER') {
        throw new BadRequestException('L’assigné doit être un technicien ou un administrateur');
      }
    }

    const data: Prisma.TicketUncheckedUpdateInput = { ...dto };

    if (dto.status !== undefined) {
      const done = dto.status === TicketStatus.RESOLVED || dto.status === TicketStatus.CLOSED;
      data.resolvedAt = done ? (ticket.resolvedAt ?? new Date()) : null;

      // Un technicien qui prend un ticket non assigné se l'assigne
      if (
        dto.status === TicketStatus.IN_PROGRESS &&
        user.role === 'TECHNICIAN' &&
        ticket.assigneeId === null &&
        dto.assigneeId === undefined
      ) {
        data.assigneeId = user.id;
      }
    }

    try {
      return await this.prisma.ticket.update({ where: { id }, data, include: ticketInclude });
    } catch (e) {
      this.handleError(e, 'Catégorie inexistante', id);
    }
  }

  async remove(id: number) {
    try {
      await this.prisma.ticket.delete({ where: { id } });
      return { deleted: true };
    } catch (e) {
      this.handleError(e, 'Ticket inexistant', id);
    }
  }

    /** Vérifie que le ticket existe et est visible pour l'utilisateur (sinon 404) */
  async ensureVisible(id: number, user: AuthUser) {
    const ticket = await this.prisma.ticket.findFirst({
      where: { AND: [{ id }, this.scope(user)] },
      select: { id: true },
    });
    if (!ticket) throw new NotFoundException(`Ticket ${id} introuvable`);
  }

  /** Statistiques du tableau de bord, limitées au périmètre de l'utilisateur */
  async stats(user: AuthUser) {
    const where = this.scope(user);

    const [groups, resolvedTickets] = await Promise.all([
      this.prisma.ticket.groupBy({ by: ['status'], where, _count: { _all: true } }),
      this.prisma.ticket.findMany({
        where: { AND: [where, { resolvedAt: { not: null } }] },
        select: { createdAt: true, resolvedAt: true },
      }),
    ]);

    const byStatus: Record<TicketStatus, number> = {
      OPEN: 0,
      IN_PROGRESS: 0,
      RESOLVED: 0,
      CLOSED: 0,
    };
    for (const g of groups) byStatus[g.status] = g._count._all;

    const totalMs = resolvedTickets.reduce(
      (sum, t) => sum + (t.resolvedAt!.getTime() - t.createdAt.getTime()),
      0,
    );
    const averageResolutionHours = resolvedTickets.length
      ? Math.round((totalMs / resolvedTickets.length / 3_600_000) * 10) / 10
      : null;

    return {
      total: Object.values(byStatus).reduce((a, b) => a + b, 0),
      open: byStatus.OPEN + byStatus.IN_PROGRESS,
      resolved: byStatus.RESOLVED + byStatus.CLOSED,
      byStatus,
      averageResolutionHours,
    };
  }

  private handleError(e: unknown, fkMessage: string, id?: number): never {
    if (e instanceof Prisma.PrismaClientKnownRequestError) {
      if (e.code === 'P2003') throw new BadRequestException(fkMessage);
      if (e.code === 'P2025') throw new NotFoundException(`Ticket ${id} introuvable`);
    }
    throw e;
  }
}