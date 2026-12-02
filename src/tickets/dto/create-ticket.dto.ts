import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { TicketPriority } from '@prisma/client';
import { IsEnum, IsInt, IsNotEmpty, IsOptional, IsString, MaxLength } from 'class-validator';

export class CreateTicketDto {
    @ApiProperty({ example: 'Imprimante du 2e étage hors service' })
    @IsString()
    @IsNotEmpty()
    @MaxLength(200)
    title!: string;

    @ApiProperty({ example: "L'imprimante affiche une erreur E-22 depuis ce matin." })
    @IsString()
    @IsNotEmpty()
    description!: string;

    @ApiPropertyOptional({ enum: TicketPriority, default: TicketPriority.MEDIUM })
    @IsOptional()
    @IsEnum(TicketPriority)
    priority?: TicketPriority;

    @ApiPropertyOptional({ example: 2 })
    @IsOptional()
    @IsInt()
    categoryId?: number;
}