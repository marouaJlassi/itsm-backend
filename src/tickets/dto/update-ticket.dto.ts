import { ApiPropertyOptional, PartialType } from '@nestjs/swagger';
import { TicketStatus } from '@prisma/client';
import { IsEnum, IsInt, IsOptional } from 'class-validator';
import { CreateTicketDto } from './create-ticket.dto.js';

export class UpdateTicketDto extends PartialType(CreateTicketDto) {
  @ApiPropertyOptional({ enum: TicketStatus })
  @IsOptional()
  @IsEnum(TicketStatus)
  status?: TicketStatus;

  @ApiPropertyOptional({ description: "Id du technicien, ou null pour désassigner", nullable: true })
  @IsOptional()
  @IsInt()
  assigneeId?: number | null;
}