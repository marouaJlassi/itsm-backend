import 'dotenv/config';
import { PrismaClient } from '@prisma/client';
import { PrismaPg } from '@prisma/adapter-pg';
import { hash } from 'argon2';

const prisma = new PrismaClient({
    adapter: new PrismaPg({ connectionString: process.env.DATABASE_URL }),
});

async function main() {
    const password = await hash('Admin1234!');
    const users = [
        { email: 'admin@itsm.local', name: 'Admin', role: 'ADMIN' as const },
        { email: 'tech@itsm.local', name: 'Technicien', role: 'TECHNICIAN' as const },
        { email: 'user@itsm.local', name: 'Utilisateur', role: 'USER' as const },
    ];
    for (const u of users) {
        await prisma.user.upsert({
            where: { email: u.email },
            update: {},
            create: { ...u, password },
        });
    }
    const categories = ['Réseau', 'Matériel', 'Logiciel', 'Accès et comptes', 'Autre'];
    for (const name of categories) {
        await prisma.category.upsert({ where: { name }, update: {}, create: { name } });
    }
}

main().finally(() => prisma.$disconnect());